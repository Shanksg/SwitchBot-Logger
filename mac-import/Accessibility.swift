import AppKit
import ApplicationServices

// Read only the signed-in SwitchBot window. No actions, input, scroll or key events.
private func attribute<T>(_ element: AXUIElement, _ key: String) -> T? {
    var result: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, key as CFString, &result) == .success else { return nil }
    return result as? T
}

func readLogView() throws -> [String] {
    guard AXIsProcessTrusted() else { throw ReaderError.access }
    let apps = NSRunningApplication.runningApplications(withBundleIdentifier: "com.wohand.wohand")
    guard apps.count == 1, apps[0].processIdentifier > 0 else { throw ReaderError.appClosed }
    let app = AXUIElementCreateApplication(apps[0].processIdentifier)
    AXUIElementSetMessagingTimeout(app, 2)
    guard let windows: [AXUIElement] = attribute(app, kAXWindowsAttribute), windows.count == 1 else {
        throw SkippedRead.window
    }
    var remaining = 1500
    var found = false
    var rows: [String] = []
    func visit(_ node: AXUIElement, depth: Int, insideList: Bool) throws {
        guard remaining > 0, depth < 32, let role: String = attribute(node, kAXRoleAttribute) else {
            throw SkippedRead.tree
        }
        remaining -= 1
        if [kAXTextFieldRole, kAXTextAreaRole, kAXButtonRole, kAXToolbarRole, kAXMenuBarRole].contains(role) {
            return
        }
        let inList = insideList || role == kAXScrollAreaRole
        if role == kAXStaticTextRole || role == kAXGroupRole || role == kAXUnknownRole || inList {
            let description: String? = attribute(node, kAXDescriptionAttribute)
            let value: String? = role == kAXStaticTextRole ? attribute(node, kAXValueAttribute) : nil
            if let text = description ?? value, !text.isEmpty {
                if text == "Logs" && !inList {
                    guard !found else { throw SkippedRead.title }
                    found = true
                } else if text == "In progress" || text.hasPrefix("Loading") {
                    throw SkippedRead.loading
                } else if inList && found {
                    rows.append(text)
                }
            }
        }
        let children: [AXUIElement] = attribute(node, kAXChildrenAttribute) ?? []
        for child in children { try visit(child, depth: depth + 1, insideList: inList) }
    }
    try visit(windows[0], depth: 0, insideList: false)
    guard found else { throw SkippedRead.title }
    guard !rows.isEmpty else { throw SkippedRead.empty }
    return ["Logs"] + rows
}
