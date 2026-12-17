import Foundation

struct Minute: Hashable {
    let day: String
    let clock: String
    let method: String
}

enum ReaderError: Error { case access, appClosed }

// Only these fixed descriptions are printed. Never include raw app text.
enum SkippedRead: String, Error {
    case partial = "partial page"
    case window = "window unavailable"
    case tree = "incomplete accessibility tree"
    case title = "missing Logs"
    case loading
    case empty = "empty list"
    case date = "missing date"
    case dayOrder = "date order"
    case timeOrder = "time order"
    case unknown = "unrecognized row"
}

// The app omits the year. Generate the possible headings in the log window,
// including weekday, rather than assuming every event belongs to this year.
func headings(ending today: Date) -> [String: String] {
    let formatter = DateFormatter()
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.calendar = Calendar(identifier: .gregorian)
    var headings: [String: String] = [:]
    for offset in 0..<30 {
        guard let date = formatter.calendar.date(byAdding: .day, value: -offset, to: today) else { continue }
        formatter.dateFormat = "yyyy-MM-dd"
        let iso = formatter.string(from: date)
        for format in ["MMM d (EEEE)", "MMM dd (EEEE)"] {
            formatter.dateFormat = format
            headings[formatter.string(from: date)] = iso
        }
    }
    return headings
}

func parseLog(_ lines: [String], today: Date) throws -> [Minute: String] {
    let days = headings(ending: today)
    guard lines.filter({ $0 == "Logs" }).count == 1 else { throw SkippedRead.title }
    if lines.contains(where: { $0 == "In progress" || $0.hasPrefix("Loading") }) {
        throw SkippedRead.loading
    }
    var undated = 0
    var dated = 0
    var current: String?
    var lastTime = "24:00"
    var page: [Minute: [String]] = [:]
    let methods = ["Passcode": "pin", "Fingerprint": "fingerprint", "Face entry": "face"]
    for line in lines.drop(while: { $0 != "Logs" }).dropFirst() {
        if let day = days[line] {
            if let current, day >= current { throw SkippedRead.dayOrder }
            current = day
            lastTime = "24:00"
            continue
        }
        if line.isEmpty { continue }
        guard let event = line.wholeMatch(of: #/(.+) ((?:[01][0-9]|2[0-3]):[0-5][0-9])/#) else {
            throw SkippedRead.unknown
        }
        let clock = String(event.2)
        // Scrolling can leave the opening day header outside the AX window.
        // Never infer that day's date from the following section.
        guard let current else {
            undated += 1
            continue
        }
        guard clock <= lastTime else { throw SkippedRead.timeOrder }
        dated += 1
        lastTime = clock
        guard line.hasPrefix("Unlocked "),
              let entry = event.1.wholeMatch(of: #/Unlocked (.+) \((Passcode|Fingerprint|Face entry)\)/#),
              let method = methods[String(entry.2)] else { continue }
        let key = Minute(day: current, clock: clock, method: method)
        let label = String(entry.1).trimmingCharacters(in: .whitespaces)
        page[key, default: []].append(label)
    }
    guard current != nil else { throw SkippedRead.date }
    guard dated > 0 else { throw SkippedRead.empty }

    guard undated == 0 else { throw SkippedRead.partial }
    return page.compactMapValues { values in
        guard values.count == 1 else { return nil }
        let label = values[0]
        guard label.unicodeScalars.count <= 60,
              label.contains(where: { $0.isLetter }),
              label.filter({ $0.isNumber }).count < 4,
              !label.contains(where: { "[]<>|\\`".contains($0) }),
              !label.contains("://"),
              !label.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }),
              !["unknown", "unassigned", "deleted", "unnamed"].contains(label.lowercased())
        else { return nil }
        return label
    }
}
