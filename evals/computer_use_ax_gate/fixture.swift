import AppKit
import Foundation
let statePath = CommandLine.arguments[1]
let readyPath = CommandLine.arguments[2]
class Fixture: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    var label: NSTextField!
    @objc func commit(_ sender: Any?) {
        try? "clicked\n".write(toFile: statePath, atomically: true, encoding: .utf8)
        label.stringValue = "CLICKED"
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(contentRect: NSRect(x: 90, y: 90, width: 480, height: 240), styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Nara CUA AppKit Fixture 20261129"
        label = NSTextField(labelWithString: "PENDING")
        label.font = NSFont.systemFont(ofSize: 26)
        label.alignment = .center
        label.frame = NSRect(x: 80, y: 145, width: 320, height: 45)
        window.contentView?.addSubview(label)
        let button = NSButton(title: "Confirmar Nara", target: self, action: #selector(commit(_:)))
        button.setButtonType(.momentaryPushIn)
        button.frame = NSRect(x: 130, y: 55, width: 220, height: 50)
        button.identifier = NSUserInterfaceItemIdentifier("nara-confirm")
        window.contentView?.addSubview(button)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        try? "ready\n".write(toFile: readyPath, atomically: true, encoding: .utf8)
        Timer.scheduledTimer(withTimeInterval: 180, repeats: false) { _ in NSApp.terminate(nil) }
    }
}
let app = NSApplication.shared
let fixture = Fixture()
app.delegate = fixture
app.setActivationPolicy(.regular)
app.run()
