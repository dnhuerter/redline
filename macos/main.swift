import AppKit
import WebKit

// The window around redline: starts the local server, shows its page, quits it again. Adapted from takemap's main.swift.
final class Host: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var view: WKWebView!
    let server = Process()
    let lifeline = Pipe()  // the server quits as soon as this closes, also after a crash

    func applicationDidFinishLaunching(_ note: Notification) {
        menus()
        let config = WKWebViewConfiguration()
        config.mediaTypesRequiringUserActionForPlayback = []
        view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        view.uiDelegate = self
        view.underPageBackgroundColor = .windowBackgroundColor
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: min(1440, screen.width - 40), height: min(900, screen.height - 40)),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "redline"
        window.minSize = NSSize(width: 720, height: 560)
        window.contentView = view
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("redline")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        start()
    }

    func start() {
        let files = Bundle.main.resourceURL!
        guard let python = try? String(contentsOf: files.appendingPathComponent("python-path"), encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines), FileManager.default.isExecutableFile(atPath: python) else {
            return fail("Python is missing. Run macos/build.sh once more.")
        }
        let output = Pipe()
        server.executableURL = URL(fileURLWithPath: python)
        server.arguments = ["-B", files.appendingPathComponent("app/server.py").path, "--with-app"]
        var environment = ProcessInfo.processInfo.environment
        environment["PYTHONPATH"] = files.appendingPathComponent("python").path
        server.environment = environment
        server.standardInput = lifeline
        server.standardOutput = output
        let logs = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0].appendingPathComponent("Logs")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        let log = logs.appendingPathComponent("redline.log")  // of the last start
        FileManager.default.createFile(atPath: log.path, contents: nil)
        if let file = try? FileHandle(forWritingTo: log) { server.standardError = file }
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let text = String(decoding: handle.availableData, as: UTF8.self)
            handle.readabilityHandler = nil
            DispatchQueue.main.async {
                if let url = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)), url.scheme == "http" {
                    self?.view.load(URLRequest(url: url))
                } else {
                    self?.fail("redline could not start. The reason is in \(log.path).")
                }
            }
        }
        do { try server.run() } catch { fail("redline could not start: \(error.localizedDescription)") }
    }

    func fail(_ text: String) {
        let alert = NSAlert()
        alert.messageText = "redline"
        alert.informativeText = text
        alert.runModal()
        NSApp.terminate(nil)
    }

    func menus() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [(String, Selector, String)]) {
            let item = NSMenuItem(), menu = NSMenu(title: title)
            for (name, action, key) in items { menu.addItem(withTitle: name, action: action, keyEquivalent: key) }
            bar.addItem(item)
            bar.setSubmenu(menu, for: item)
        }
        menu("redline", [("Hide redline", #selector(NSApplication.hide(_:)), "h"), ("Quit redline", #selector(NSApplication.terminate(_:)), "q")])
        menu("Edit", [("Undo", Selector(("undo:")), "z"), ("Redo", Selector(("redo:")), "Z"), ("Cut", #selector(NSText.cut(_:)), "x"),
                      ("Copy", #selector(NSText.copy(_:)), "c"), ("Paste", #selector(NSText.paste(_:)), "v"), ("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("Window", [("Close", #selector(NSWindow.performClose(_:)), "w"), ("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")])
        NSApp.mainMenu = bar
    }

    // The page asks for a file.
    func webView(_ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.audio]
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    // Nothing but redline's own page opens in this window.
    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url?.host == "127.0.0.1" ? .allow : .cancel)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ note: Notification) {
        try? lifeline.fileHandleForWriting.close()
        if server.isRunning { server.terminate() }
    }
}

let app = NSApplication.shared
let host = Host()
app.delegate = host
app.setActivationPolicy(.regular)
app.run()
