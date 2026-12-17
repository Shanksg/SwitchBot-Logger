import AppKit

enum ExportError: Error {
    case empty, changed, clipboard
}

// Transfer only named app rows. HA is the sole source of Bluetooth IDs.
func makeExport(_ page: [String], today: Date) throws -> String {
    let names = try parseLog(page, today: today)
    let rows = names.map { key, name in
        return "\(key.day) \(key.clock) \(key.method) \(name)"
    }.sorted(by: >)
    guard !rows.isEmpty, rows.count <= 500 else { throw ExportError.empty }
    return (["SWITCHBOT-LOGS/1 " + TimeZone.current.identifier] + rows).joined(separator: "\n")
}

func copyLogExport() throws {
    let text = try makeExport(readLogView(), today: Date())
    Thread.sleep(forTimeInterval: 1)
    guard try makeExport(readLogView(), today: Date()) == text else { throw ExportError.changed }
    // Only wait for input or signals, never access the pasteboard off the main thread.
    let done = DispatchSemaphore(value: 0)
    let interrupts = [SIGINT, SIGTERM, SIGHUP].map { number in
        signal(number, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: number, queue: .global())
        source.setEventHandler { done.signal() }
        source.resume()
        return source
    }
    defer { for source in interrupts { source.cancel() } }
    let board = NSPasteboard.general
    board.prepareForNewContents(with: .currentHostOnly)
    guard board.setString(text, forType: .string) else { throw ExportError.clipboard }
    let version = board.changeCount
    print("Copied \(text.split(separator: "\n").count - 1) named events. Paste into Match names from app history on this Mac.")
    print("Press Return after pasting. This copy expires in five minutes. A newer clipboard item will be left alone.")
    DispatchQueue.global().async {
        _ = readLine()
        done.signal()
    }
    _ = done.wait(timeout: .now() + 300)
    if board.changeCount == version { board.clearContents() }
}
