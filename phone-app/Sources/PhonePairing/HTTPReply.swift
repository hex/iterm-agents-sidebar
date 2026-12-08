// ABOUTME: Parses a single, length-delimited HTTP/1.1 response on a closing connection.
import Foundation

public enum HTTPReplyError: Error, Equatable {
    case missingHeadEnd
    case invalidHeadByte(offset: Int, byte: UInt8)
    case invalidStatusLine(String)
    case invalidHeader(String)
    case duplicateHeader(String)
    case unsupportedTransferEncoding(String)
    case invalidConnection(String?)
    case invalidContentLength(String?)
    case bodyLength(expected: Int, actual: Int)
}

public struct HTTPReply: Sendable {
    public let status: Int
    public let headers: [String: String]
    public let body: Data

    private static let headEnd = Data([13, 10, 13, 10])
    private static let fieldNameBytes = Set("!#$%&'*+-.^_\u{60}|~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz".utf8)
    private static let optionalWhitespace = CharacterSet(charactersIn: " \t")

    public static func parse(_ bytes: Data) throws(HTTPReplyError) -> HTTPReply {
        guard let boundary = bytes.range(of: headEnd) else { throw .missingHeadEnd }
        let head = bytes[..<boundary.lowerBound]
        for (offset, byte) in head.enumerated()
            where !(32...126).contains(byte) && byte != 9 && byte != 10 && byte != 13 {
            throw .invalidHeadByte(offset: offset, byte: byte)
        }
        let lines = String(decoding: head, as: UTF8.self).components(separatedBy: "\r\n")
        let statusLine = lines[0]
        let parts = statusLine.split(separator: " ", maxSplits: 2, omittingEmptySubsequences: false)
        guard parts.count == 3, parts[0] == "HTTP/1.1", parts[1].utf8.count == 3,
              parts[1].utf8.allSatisfy(isASCIIDigit), let status = Int(parts[1]), (200...599).contains(status),
              !parts[2].isEmpty, parts[2].utf8.allSatisfy({ (32...126).contains($0) }) else {
            throw .invalidStatusLine(statusLine)
        }

        var headers: [String: String] = [:]
        for line in lines.dropFirst() {
            guard let colon = line.firstIndex(of: ":") else { throw .invalidHeader(line) }
            let fieldName = line[..<colon]
            let value = line[line.index(after: colon)...]
            guard !fieldName.isEmpty, fieldName.utf8.allSatisfy(fieldNameBytes.contains),
                  value.utf8.allSatisfy({ (32...126).contains($0) || $0 == 9 }) else {
                throw .invalidHeader(line)
            }
            let name = fieldName.lowercased()
            guard headers[name] == nil else { throw .duplicateHeader(name) }
            headers[name] = value.trimmingCharacters(in: optionalWhitespace)
        }
        if let encoding = headers["transfer-encoding"] { throw .unsupportedTransferEncoding(encoding) }
        guard headers["connection"]?.lowercased() == "close" else {
            throw .invalidConnection(headers["connection"])
        }
        guard let length = headers["content-length"], !length.isEmpty,
              length.utf8.allSatisfy(isASCIIDigit), let expected = Int(length) else {
            throw .invalidContentLength(headers["content-length"])
        }
        let body = bytes[boundary.upperBound...]
        guard body.count == expected else { throw .bodyLength(expected: expected, actual: body.count) }
        return HTTPReply(status: status, headers: headers, body: Data(body))
    }
}

func isASCIIDigit(_ byte: UInt8) -> Bool {
    (48...57).contains(byte)
}

public extension HTTPReplyError {
    /// What the pairing screen says of a pairing reply it could not read, quoting what the Mac sent as the panel does.
    var pairingNotice: String {
        "The Mac’s HTTP reply was invalid. \(panelNotice)"
    }

    /// What the panel says of a panel reply it could not read, quoting at most 80 bytes of what the Mac sent.
    var panelNotice: String {
        switch self {
        case .missingHeadEnd:
            "The panel reply has no HTTP header terminator."
        case let .invalidHeadByte(offset, byte):
            "Invalid HTTP header byte \(byte) at offset \(offset)."
        case let .invalidStatusLine(line):
            "Invalid HTTP status line \(preview(line))."
        case let .invalidHeader(line):
            "Invalid HTTP header \(preview(line))."
        case let .duplicateHeader(name):
            "Duplicate HTTP header \(preview(name))."
        case let .unsupportedTransferEncoding(value):
            "Unsupported HTTP Transfer-Encoding \(preview(value))."
        case let .invalidConnection(value):
            "Expected HTTP Connection close. Received \(preview(value))."
        case let .invalidContentLength(value):
            "Expected a numeric HTTP Content-Length. Received \(preview(value))."
        case let .bodyLength(expected, actual):
            "HTTP Content-Length is \(expected) bytes, but the reply body has \(actual) bytes."
        }
    }

    private func preview(_ value: String?) -> String {
        guard let value else { return "no value" }
        return echoed(value)
    }
}
