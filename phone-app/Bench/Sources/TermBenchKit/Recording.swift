// ABOUTME: A recorded tmux client stream: its bytes, when each read arrived, and tmux's screen at each mark.
// ABOUTME: Loads the pair Tools/record.py writes: <name>.stream.z (raw DEFLATE) and <name>.json.
import Foundation

public struct Recording: Sendable {
    public struct Chunk: Sendable, Equatable {
        /// Milliseconds since the client attached.
        public let atMilliseconds: Double
        public let length: Int
    }

    public struct Mark: Sendable, Decodable {
        public let name: String
        /// The stream's length when tmux's screen read as `screen`.
        public let offset: Int
        public let cursor: [Int]
        /// tmux's own rendering of the pane (capture-pane), one string per row, trailing blanks trimmed.
        public let screen: [String]
    }

    public let scenario: String
    public let cols: Int
    public let rows: Int
    public let bytes: [UInt8]
    /// Empty for a stream that is only ever replayed as fast as an engine takes it.
    public let chunks: [Chunk]
    public let marks: [Mark]

    public func mark(_ name: String) -> Mark {
        guard let mark = marks.first(where: { $0.name == name }) else {
            preconditionFailure("recording \(scenario) has no mark \(name); it has \(marks.map(\.name))")
        }
        return mark
    }

    /// The bytes that arrived between two offsets, cut at the recorded reads, each with its arrival time.
    public func pacedChunks(from start: Int, to end: Int) -> [(atMilliseconds: Double, bytes: ArraySlice<UInt8>)] {
        var result: [(Double, ArraySlice<UInt8>)] = []
        var offset = 0
        for chunk in chunks {
            let lower = max(offset, start), upper = min(offset + chunk.length, end)
            if lower < upper { result.append((chunk.atMilliseconds, bytes[lower..<upper])) }
            offset += chunk.length
        }
        return result
    }

    public enum LoadError: Error, CustomStringConvertible {
        case unreadable(URL, any Error)
        case undecompressable(URL, any Error)
        case lengthMismatch(String, chunks: Int, bytes: Int)

        public var description: String {
            switch self {
            case .unreadable(let url, let error): "cannot read \(url.path): \(error)"
            case .undecompressable(let url, let error): "cannot inflate \(url.path): \(error)"
            case .lengthMismatch(let name, let chunks, let bytes):
                "recording \(name): its chunks add up to \(chunks) bytes but the stream holds \(bytes)"
            }
        }
    }

    private struct Header: Decodable {
        let scenario: String
        let cols: Int
        let rows: Int
        let chunks: [[Double]]
        let marks: [Mark]
    }

    public static func load(_ name: String, from directory: URL) throws -> Recording {
        let streamURL = directory.appendingPathComponent("\(name).stream.z")
        let headerURL = directory.appendingPathComponent("\(name).json")
        let compressed: Data, headerData: Data
        do {
            compressed = try Data(contentsOf: streamURL)
            headerData = try Data(contentsOf: headerURL)
        } catch {
            throw LoadError.unreadable(directory.appendingPathComponent(name), error)
        }
        let inflated: Data
        do {
            inflated = try (compressed as NSData).decompressed(using: .zlib) as Data
        } catch {
            throw LoadError.undecompressable(streamURL, error)
        }
        let header = try JSONDecoder().decode(Header.self, from: headerData)
        let chunks = header.chunks.map { Chunk(atMilliseconds: $0[0], length: Int($0[1])) }
        let total = chunks.reduce(0) { $0 + $1.length }
        if !chunks.isEmpty && total != inflated.count {
            throw LoadError.lengthMismatch(name, chunks: total, bytes: inflated.count)
        }
        return Recording(scenario: header.scenario, cols: header.cols, rows: header.rows,
                         bytes: [UInt8](inflated), chunks: chunks, marks: header.marks)
    }

    /// A stream with no header of its own (the raw `seq` output), replayed on the grid of `grid`.
    public static func loadRaw(_ name: String, from directory: URL, grid: Recording) throws -> Recording {
        let url = directory.appendingPathComponent("\(name).stream.z")
        let compressed: Data
        do { compressed = try Data(contentsOf: url) } catch { throw LoadError.unreadable(url, error) }
        let inflated: Data
        do { inflated = try (compressed as NSData).decompressed(using: .zlib) as Data } catch {
            throw LoadError.undecompressable(url, error)
        }
        return Recording(scenario: name, cols: grid.cols, rows: grid.rows, bytes: [UInt8](inflated), chunks: [],
                         marks: [])
    }
}
