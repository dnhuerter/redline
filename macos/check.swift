import AppKit
import WebKit

// Opens a page in WebKit, the engine of the Mac app, without showing a window, runs a script and takes a picture.
//     swift check.swift http://127.0.0.1:8799/ 1440 900 dark picture.png 'return document.title'
let args = CommandLine.arguments
final class Check: NSObject, WKNavigationDelegate {
    let view: WKWebView
    let window: NSWindow
    override init() {
        let config = WKWebViewConfiguration(), size = NSRect(x: 0, y: 0, width: Int(args[2])!, height: Int(args[3])!)
        config.mediaTypesRequiringUserActionForPlayback = []
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addUserScript(WKUserScript(source: "window.errors=[];onerror=(...e)=>errors.push(e.join(' '));onunhandledrejection=e=>errors.push(String(e.reason))",
                                                                injectionTime: .atDocumentStart, forMainFrameOnly: true))
        view = WKWebView(frame: size, configuration: config)
        window = NSWindow(contentRect: size, styleMask: .borderless, backing: .buffered, defer: false)
        super.init()
        window.contentView = view
        window.appearance = NSAppearance(named: args[4] == "dark" ? .darkAqua : .aqua)
        view.navigationDelegate = self
        view.load(URLRequest(url: URL(string: args[1])!))
    }
    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        Task { @MainActor in
            try await Task.sleep(nanoseconds: 1_500_000_000)
            do { print(try await view.callAsyncJavaScript(args[6], arguments: [:], in: nil, contentWorld: .page) ?? "nothing") } catch { print("script failed:", error) }
            print("errors:", try await view.callAsyncJavaScript("return errors", arguments: [:], in: nil, contentWorld: .page) ?? "")
            let shot = WKSnapshotConfiguration()
            shot.snapshotWidth = NSNumber(value: Int(args[2])! * 2 / Int(NSScreen.main?.backingScaleFactor ?? 1))
            let image = try await view.takeSnapshot(configuration: shot)
            let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
            try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: args[5]))
            exit(0)
        }
    }
}
NSApplication.shared.setActivationPolicy(.prohibited)
let check = Check()
DispatchQueue.main.asyncAfter(deadline: .now() + 40) { print("too slow"); exit(1) }
NSApplication.shared.run()
