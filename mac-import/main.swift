import AppKit

print("Open the same lock’s English Logs in SwitchBot. Load older entries and return to the top.")
print("This replaces the local clipboard with event times, methods and display names.")
print("Clipboard managers may keep copies. Press Return to copy or Ctrl-C to cancel.")
guard readLine() != nil else { exit(1) }
do {
    try copyLogExport()
} catch {
    switch error {
    case ReaderError.access:
        print("Check macOS Accessibility permission for the Terminal or reader.")
    case ReaderError.appClosed:
        print("Open one copy of SwitchBot with the lock’s Logs visible.")
    case let reason as SkippedRead:
        print("Could not read Logs (\(reason.rawValue)). Check English, 24-hour time and date headings.")
    case ExportError.changed:
        print("Logs changed while reading. Wait for loading to finish and try again.")
    case ExportError.empty:
        print("No usable export. Load between 1 and 500 named unlocks.")
    default:
        print("Could not copy the export.")
    }
    exit(1)
}
