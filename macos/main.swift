// main.swift - the emulator as a macOS app.
//
// The engine is a small Linux: here it runs in a virtual machine (Virtualization.framework, part of macOS), without a network. The app
// carries each connection to localhost into it through a vsock, shares /Volumes and the user's folder with it, and shows the console in
// a WebKit window. On closing, the engine ejects the USB drives, so that whatever is left gets written, and is switched off.
//
// Data: ~/Library/Application Support/XDJ-RX3 Emulator (the console's disk, the log). Tracks and backups: Documents/XDJ-RX3 Emulator.
//   "XDJ-RX3 Emulator" --selftest <folder>     starts the engine, loads the first page, writes what it found and quits (for the CI)
import AppKit
import Virtualization
import WebKit

let product = "XDJ-RX3 Emulator"
let italian = (Locale.preferredLanguages.first ?? "en").hasPrefix("it")
let words: [String: String] = [
  "Starting the engine…": "Avvio il motore…", "Saving to the USB drives…": "Salvo sulle chiavette…", "Switching the console off…": "Spengo la console…",
  "The emulator could not start": "L’emulatore non è partito", "The emulator has stopped": "L’emulatore si è spento", "Not everything reached the USB drive": "Non tutto è arrivato sulla chiavetta",
  "What is missing stays in the emulator, which tries again the next time you insert the drive.": "Quello che manca resta nell’emulatore, che ci riprova da solo la prossima volta che la inserisci.",
  "This Mac cannot run virtual machines.": "Questo Mac non può far girare macchine virtuali.", "The engine does not answer.": "Il motore non risponde.", "These are the last lines of the log:": "Queste sono le ultime righe del registro:",
  "Close": "Chiudi", "Open the log": "Apri il registro", "About": "Informazioni su", "Hide": "Nascondi", "Quit": "Esci da", "Edit": "Modifica", "Cut": "Taglia", "Copy": "Copia", "Paste": "Incolla", "Select All": "Seleziona tutto", "View": "Vista", "Full Screen": "Schermo intero", "Window": "Finestra", "Minimize": "Contrai",
]
func T(_ s: String) -> String { italian ? words[s] ?? s : s }

struct Places {
  static let files = FileManager.default
  static let data = files.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent(product)
  static let user = files.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent(product)
  static let host = data.appendingPathComponent("host"), disk = data.appendingPathComponent("console.img"), log = data.appendingPathComponent("start.log")
  static func make() throws { for d in [data, user, host] { try files.createDirectory(at: d, withIntermediateDirectories: true) } }
}
struct Failure: Error { let text: String }

/// The virtual machine. Everything that touches it runs on the main queue, as the framework requires.
final class Engine: NSObject, VZVirtualMachineDelegate {
  private(set) var machine: VZVirtualMachine!, port: UInt16 = 0
  var onStop: (() -> Void)?
  private var listener: Int32 = -1, volumes: Timer?
  static let inside: UInt32 = 4480                         // the port the engine listens on, inside

  func start() throws {
    guard VZVirtualMachine.isSupported else { throw Failure(text: T("This Mac cannot run virtual machines.")) }
    let bundle = Bundle.main.resourceURL!
    try Places.make()
    if !Places.files.fileExists(atPath: Places.disk.path) {        // takes up only what is written to it
      Places.files.createFile(atPath: Places.disk.path, contents: nil)
      let f = try FileHandle(forWritingTo: Places.disk); try f.truncate(atOffset: 16 << 30); try f.close()
    }
    try Data().write(to: Places.log)
    try writeVolumes()
    let c = VZVirtualMachineConfiguration()
    c.cpuCount = min(max(4, ProcessInfo.processInfo.activeProcessorCount - 2), VZVirtualMachineConfiguration.maximumAllowedCPUCount, ProcessInfo.processInfo.activeProcessorCount)
    c.memorySize = 2 << 30
    let boot = VZLinuxBootLoader(kernelURL: bundle.appendingPathComponent("vmlinuz"))
    boot.commandLine = "console=hvc0 root=/dev/vda ro quiet loglevel=4 init=/opt/rx3/engine/vm-init.sh rx3.port=\(Engine.inside) rx3.utc=\(TimeZone.current.secondsFromGMT() / 60)"
    c.bootLoader = boot
    c.storageDevices = [
      VZVirtioBlockDeviceConfiguration(attachment: try VZDiskImageStorageDeviceAttachment(url: bundle.appendingPathComponent("engine.img"), readOnly: true)),
      VZVirtioBlockDeviceConfiguration(attachment: try VZDiskImageStorageDeviceAttachment(url: Places.disk, readOnly: false)),
    ]
    c.directorySharingDevices = [("user", Places.user), ("host", Places.host), ("volumes", URL(fileURLWithPath: "/Volumes"))].map { tag, url in
      let d = VZVirtioFileSystemDeviceConfiguration(tag: tag); d.share = VZSingleDirectoryShare(directory: VZSharedDirectory(url: url, readOnly: false)); return d
    }
    c.socketDevices = [VZVirtioSocketDeviceConfiguration()]
    c.entropyDevices = [VZVirtioEntropyDeviceConfiguration()]
    c.memoryBalloonDevices = [VZVirtioTraditionalMemoryBalloonDeviceConfiguration()]
    let serial = VZVirtioConsoleDeviceSerialPortConfiguration()
    serial.attachment = VZFileHandleSerialPortAttachment(fileHandleForReading: nil, fileHandleForWriting: try FileHandle(forWritingTo: Places.log))
    c.serialPorts = [serial]
    try c.validate()
    machine = VZVirtualMachine(configuration: c); machine.delegate = self
    try listen()
    machine.start { [weak self] result in if case .failure(let e) = result { try? "\(e)\n".write(to: Places.log, atomically: false, encoding: .utf8); self?.stopped() } }
    volumes = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self] _ in try? self?.writeVolumes() }
  }

  // ---- localhost -> vsock
  private func listen() throws {
    for p in UInt16(4480)...4499 {
      let s = socket(AF_INET, SOCK_STREAM, 0); var yes: Int32 = 1
      setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &yes, 4)
      var a = sockaddr_in(); a.sin_family = sa_family_t(AF_INET); a.sin_port = p.bigEndian; a.sin_addr.s_addr = inet_addr("127.0.0.1"); a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
      let ok = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { Darwin.bind(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } } == 0 && Darwin.listen(s, 64) == 0
      if ok { listener = s; port = p; break }
      close(s)
    }
    if listener < 0 { throw Failure(text: T("The emulator could not start")) }
    let l = listener
    Thread.detachNewThread { [weak self] in
      while true {
        let c = accept(l, nil, nil)
        if c < 0 { if errno == EINTR || errno == ECONNABORTED { continue }; return }
        var yes: Int32 = 1; setsockopt(c, IPPROTO_TCP, TCP_NODELAY, &yes, 4); setsockopt(c, SOL_SOCKET, SO_NOSIGPIPE, &yes, 4)
        DispatchQueue.main.async { self?.carry(c) }
      }
    }
  }
  private func carry(_ client: Int32) {
    guard machine.state == .running, let device = machine.socketDevices.first as? VZVirtioSocketDevice else { close(client); return }
    device.connect(toPort: Engine.inside) { result in
      guard case .success(let connection) = result else { close(client); return }
      let far = connection.fileDescriptor; let done = DispatchGroup(); var yes: Int32 = 1
      setsockopt(far, SOL_SOCKET, SO_NOSIGPIPE, &yes, 4)
      for (from, to) in [(client, far), (far, client)] {
        done.enter()
        let t = Thread {
          let size = 1 << 18, buffer = UnsafeMutableRawPointer.allocate(byteCount: size, alignment: 16); defer { buffer.deallocate(); shutdown(to, SHUT_WR); done.leave() }
          while true {
            let n = read(from, buffer, size); if n < 0 && errno == EINTR { continue }; if n <= 0 { return }
            var sent = 0
            while sent < n { let w = write(to, buffer + sent, n - sent); if w < 0 { if errno == EINTR { continue }; shutdown(from, SHUT_RD); return }; sent += w }
          }
        }
        t.qualityOfService = .userInteractive; t.start()
      }
      done.notify(queue: .main) { close(client); connection.close() }
    }
  }

  // ---- what is in /Volumes, for the engine: from inside, a shared folder does not say what file system it is
  private var lastVolumes = Data()
  private func writeVolumes() throws {
    let keys: [URLResourceKey] = [.volumeNameKey, .volumeTotalCapacityKey, .volumeUUIDStringKey, .volumeLocalizedFormatDescriptionKey, .volumeIsInternalKey, .volumeIsLocalKey, .volumeIsReadOnlyKey]
    var list: [[String: Any]] = []
    for url in Places.files.mountedVolumeURLs(includingResourceValuesForKeys: keys, options: [.skipHiddenVolumes]) ?? [] where url.path.hasPrefix("/Volumes/") {
      guard let v = try? url.resourceValues(forKeys: Set(keys)), v.volumeIsLocal == true, v.volumeIsInternal != true, v.volumeIsReadOnly != true else { continue }
      list.append(["path": url.path, "label": v.volumeName ?? url.lastPathComponent, "fs": v.volumeLocalizedFormatDescription ?? "", "size": v.volumeTotalCapacity ?? 0, "free": 0, "serial": v.volumeUUIDString ?? ""])
    }
    let data = try JSONSerialization.data(withJSONObject: list, options: [.sortedKeys])
    if data != lastVolumes { try data.write(to: Places.host.appendingPathComponent("volumes.json"), options: .atomic); lastVolumes = data }
  }

  // ---- the engine's API
  var url: URL { URL(string: "http://localhost:\(port)/")! }
  func ask(_ path: String, post: Bool = false, _ done: @escaping ([String: Any]?) -> Void) {
    var r = URLRequest(url: URL(string: "http://127.0.0.1:\(port)\(path)")!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 4)
    if post { r.httpMethod = "POST"; r.httpBody = Data("{}".utf8); r.setValue("application/json", forHTTPHeaderField: "Content-Type") }
    URLSession.shared.dataTask(with: r) { data, _, _ in
      let o = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]; DispatchQueue.main.async { done(o) }
    }.resume()
  }
  /// Ejects the drives and switches off. Gives back what could not be saved.
  func stop(_ say: @escaping (String) -> Void, _ done: @escaping (String) -> Void) {
    say(T("Saving to the USB drives…")); let end = Date() + 185
    func off(_ failed: String) {
      say(T("Switching the console off…")); onStop = nil; let limit = Date() + 12
      ask("/api/stop", post: true) { _ in
        func look() { if self.machine.state != .running { done(failed); return }
          if Date() > limit { self.machine.stop { _ in done(failed) }; return }
          DispatchQueue.main.asyncAfter(deadline: .now() + 0.2, execute: look) }
        look()
      }
    }
    func wait() {
      ask("/api/status") { s in
        guard let s = s, s["setup"] == nil, Date() < end else { off(""); return }
        if s["leaving"] as? String == "done" {
          let usb = s["usb"] as? [[String: Any]] ?? []
          off(usb.compactMap { u in (u["state"] as? String).flatMap { $0.hasPrefix("error: ") ? "USB \(u["slot"] ?? ""): \($0.dropFirst(7))" : nil } }.joined(separator: "\n")); return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2, execute: wait)
      }
    }
    ask("/api/shutdown", post: true) { _ in wait() }
  }
  func guestDidStop(_ m: VZVirtualMachine) { stopped() }
  func virtualMachine(_ m: VZVirtualMachine, didStopWithError error: Error) { stopped() }
  private func stopped() { let f = onStop; onStop = nil; f?() }
  static func tail(_ n: Int = 8) -> String { ((try? String(contentsOf: Places.log, encoding: .utf8)) ?? "").split(separator: "\n").suffix(n).joined(separator: "\n") }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, WKDownloadDelegate {
  let engine = Engine(); var window: NSWindow!, web: WKWebView!, note: NSTextField!, spin: NSProgressIndicator!
  var closing = false, up = false, asked = false
  let test: URL? = CommandLine.arguments.firstIndex(of: "--selftest").map { URL(fileURLWithPath: CommandLine.arguments[$0 + 1]) }

  func applicationDidFinishLaunching(_ n: Notification) {
    menus()
    let c = WKWebViewConfiguration(); c.mediaTypesRequiringUserActionForPlayback = []
    if #available(macOS 12.3, *) { c.preferences.isElementFullscreenEnabled = true }
    // the page talks to the Windows app through chrome.webview: the same door, here
    c.userContentController.addUserScript(WKUserScript(source: "window.chrome = { webview: { postMessage: m => webkit.messageHandlers.app.postMessage(m), addEventListener: (_, f) => { window.rx3Tell = f; } } };", injectionTime: .atDocumentStart, forMainFrameOnly: true))
    c.userContentController.add(self, name: "app")
    web = WKWebView(frame: .zero, configuration: c); web.navigationDelegate = self; web.uiDelegate = self; web.isHidden = true
    if #available(macOS 12.0, *) { web.underPageBackgroundColor = .black }
    let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    window = NSWindow(contentRect: screen.insetBy(dx: screen.width * 0.08, dy: screen.height * 0.06), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
    window.title = product; window.appearance = NSAppearance(named: .darkAqua); window.backgroundColor = .black; window.minSize = NSSize(width: 1000, height: 640); window.collectionBehavior = [.fullScreenPrimary]; window.delegate = self; window.isReleasedWhenClosed = false
    note = NSTextField(labelWithString: T("Starting the engine…")); note.font = .systemFont(ofSize: 16); note.textColor = .white
    spin = NSProgressIndicator(); spin.style = .spinning; spin.controlSize = .small; spin.startAnimation(nil)
    let row = NSStackView(views: [spin, note]); row.spacing = 12
    let box = NSView(); for v in [web!, row] { v.translatesAutoresizingMaskIntoConstraints = false; box.addSubview(v) }
    NSLayoutConstraint.activate([web.topAnchor.constraint(equalTo: box.topAnchor), web.bottomAnchor.constraint(equalTo: box.bottomAnchor), web.leadingAnchor.constraint(equalTo: box.leadingAnchor), web.trailingAnchor.constraint(equalTo: box.trailingAnchor),
      row.centerXAnchor.constraint(equalTo: box.centerXAnchor), row.centerYAnchor.constraint(equalTo: box.centerYAnchor)])
    window.contentView = box; window.setFrameAutosaveName("console"); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
    if test == nil { window.toggleFullScreen(nil) }
    engine.onStop = { [weak self] in self?.trouble(T("The emulator has stopped")) }
    do { try engine.start(); wait(until: Date() + 90) } catch { trouble(T("The emulator could not start"), (error as? Failure)?.text ?? error.localizedDescription) }
  }
  func wait(until end: Date) {
    engine.ask("/api/status") { s in
      if self.closing { return }
      if s != nil { self.up = true; self.web.load(URLRequest(url: self.engine.url)); return }
      if Date() > end { self.trouble(T("The emulator could not start"), T("The engine does not answer.")); return }
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.wait(until: end) }
    }
  }

  // ---- the page
  func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
    web.isHidden = false; window.makeFirstResponder(web); tellFull()
    if let folder = test { DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.report(to: folder) } }
  }
  func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, preferences p: WKWebpagePreferences, decisionHandler h: @escaping (WKNavigationActionPolicy, WKWebpagePreferences) -> Void) {
    if #available(macOS 11.3, *), a.shouldPerformDownload { h(.download, p); return }
    guard let u = a.request.url else { h(.cancel, p); return }
    if u.host == "localhost" || u.scheme == "about" { h(.allow, p) } else { if u.scheme == "https" { NSWorkspace.shared.open(u) }; h(.cancel, p) }
  }
  @available(macOS 11.3, *) func webView(_ w: WKWebView, navigationAction a: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
  @available(macOS 11.3, *) func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler h: @escaping (URL?) -> Void) {
    let folder = Places.files.urls(for: .downloadsDirectory, in: .userDomainMask)[0], base = (name as NSString).deletingPathExtension, ext = (name as NSString).pathExtension
    var u = folder.appendingPathComponent(name), n = 2
    while Places.files.fileExists(atPath: u.path) { u = folder.appendingPathComponent("\(base) \(n).\(ext)"); n += 1 }
    h(u)
  }
  func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler h: @escaping ([URL]?) -> Void) {
    let o = NSOpenPanel(); o.allowsMultipleSelection = p.allowsMultipleSelection; o.beginSheetModal(for: window) { h($0 == .OK ? o.urls : nil) }
  }
  func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }
  func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
    switch m.body as? String { case "full": window.toggleFullScreen(nil); case "close": window.performClose(nil); case "leave": leave(); case "stay": asked = false; default: break }
  }
  func tellFull() { web.evaluateJavaScript("window.rx3Tell?.({ data: { app: 'full', on: \(window.styleMask.contains(.fullScreen)) } })") }
  func windowDidEnterFullScreen(_ n: Notification) { tellFull() }
  func windowDidExitFullScreen(_ n: Notification) { tellFull() }

  // ---- closing: the page asks if a track is playing or being recorded
  func windowShouldClose(_ s: NSWindow) -> Bool {
    if closing { return true }
    if !up { closing = true; NSApp.terminate(nil); return false }
    if asked { return false }
    asked = true
    web.evaluateJavaScript("window.rx3Leave ? rx3Leave(true) : 'go'") { r, _ in if r as? String != "ask" { self.leave() } }
    return false
  }
  func applicationShouldTerminate(_ a: NSApplication) -> NSApplication.TerminateReply {
    if closing || !up { return .terminateNow }
    window.performClose(nil); return .terminateCancel
  }
  func leave() {
    if closing { return }
    closing = true; web.isHidden = true
    engine.stop({ self.note.stringValue = $0 }) { failed in
      if !failed.isEmpty { let a = NSAlert(); a.messageText = T("Not everything reached the USB drive"); a.informativeText = T("What is missing stays in the emulator, which tries again the next time you insert the drive.") + "\n\n" + failed; a.runModal() }
      NSApp.terminate(nil)
    }
  }
  func trouble(_ title: String, _ text: String = "") {
    if closing { return }
    if let folder = test { try? "FAILED: \(title) \(text)\n\(Engine.tail(60))".write(to: folder.appendingPathComponent("report.txt"), atomically: true, encoding: .utf8); exit(1) }
    closing = true; web.isHidden = true; note.stringValue = title; spin.isHidden = true
    let a = NSAlert(); a.alertStyle = .critical; a.messageText = title; a.informativeText = (text.isEmpty ? "" : text + "\n\n") + T("These are the last lines of the log:") + "\n" + Engine.tail(); a.addButton(withTitle: T("Close")); a.addButton(withTitle: T("Open the log"))
    if a.runModal() == .alertSecondButtonReturn { NSWorkspace.shared.open(Places.log) }
    NSApp.terminate(nil)
  }

  /// For the CI, where there is no firmware: the engine answered, the page is there; what this WebKit can do for the console.
  func report(to folder: URL) {
    let js = "JSON.stringify({ title: document.title, heading: document.querySelector('h1')?.textContent, isolated: self.crossOriginIsolated, sharedMemory: typeof SharedArrayBuffer !== 'undefined', worklet: typeof AudioWorkletNode !== 'undefined', offscreen: typeof HTMLCanvasElement.prototype.transferControlToOffscreen === 'function', agent: navigator.userAgent })"
    web.evaluateJavaScript(js) { r, e in
      self.web.takeSnapshot(with: nil) { image, _ in
        if let t = image?.tiffRepresentation, let b = NSBitmapImageRep(data: t) { try? b.representation(using: .png, properties: [:])?.write(to: folder.appendingPathComponent("page.png")) }
        let t0 = Date()
        self.closing = true
        self.engine.stop({ _ in }) { _ in
          try? "\(r ?? e ?? "nothing")\nstopped in \(Date().timeIntervalSince(t0)) s\n\n\(Engine.tail(60))".write(to: folder.appendingPathComponent("report.txt"), atomically: true, encoding: .utf8); exit(0)
        }
      }
    }
  }

  func menus() {
    let bar = NSMenu()
    func menu(_ title: String, _ items: [(String, Selector, String)]) { let m = NSMenu(title: title); for (t, s, k) in items { m.addItem(NSMenuItem(title: t, action: s, keyEquivalent: k)) }; let i = NSMenuItem(); i.submenu = m; bar.addItem(i) }
    menu(product, [(T("About") + " " + product, #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), (T("Hide") + " " + product, #selector(NSApplication.hide(_:)), "h"), (T("Quit") + " " + product, #selector(NSApplication.terminate(_:)), "q")])
    menu(T("Edit"), [(T("Cut"), #selector(NSText.cut(_:)), "x"), (T("Copy"), #selector(NSText.copy(_:)), "c"), (T("Paste"), #selector(NSText.paste(_:)), "v"), (T("Select All"), #selector(NSText.selectAll(_:)), "a")])
    menu(T("View"), [(T("Full Screen"), #selector(NSWindow.toggleFullScreen(_:)), "f")])
    menu(T("Window"), [(T("Minimize"), #selector(NSWindow.performMiniaturize(_:)), "m"), (T("Close"), #selector(NSWindow.performClose(_:)), "w")])
    NSApp.mainMenu = bar
  }
}

let app = NSApplication.shared, delegate = App()
app.setActivationPolicy(.regular); app.delegate = delegate; app.run()
