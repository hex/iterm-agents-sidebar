// ABOUTME: The phone side of one run: connects to the Mac's sender, decodes each unit with VideoToolbox, reads its frame
// ABOUTME: marker and echoes the unit's number with its receive and decode times on the same connection.
import CoreVideo
import Foundation
import Network

/// The clock of every stamp the phone sends: continuous across sleep, in ns. The Mac maps it to its own clock from
/// round trips.
func phoneNow() -> UInt64 { clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) }

/// Message kinds, both ways; each message is the kind (1 byte), the payload's length (4 bytes, big-endian), the payload.
enum Kind: UInt8 {
    case hello = 0, unit = 1, notice = 2, ping = 3, end = 4
    case echo = 0x10, pong = 0x11, heard = 0x12
}

/// What an echo carries in place of a frame index when the picture gave none.
enum EchoMarker {
    static let corrupt: Int32 = -1
    static let unread: Int32 = -2
    static let decodeError: Int32 = -3
    /// A P-frame whose predecessor was not decoded: never given to the decoder (decision 11's rule).
    static let notDecoded: Int32 = -4
}

extension Data {
    func bigEndian<T: FixedWidthInteger>(_: T.Type, at offset: Int) -> T {
        var value = T.zero
        for byte in self[(startIndex + offset)..<(startIndex + offset + MemoryLayout<T>.size)] { value = value << 8 | T(byte) }
        return value
    }

    mutating func appendBigEndian<T: FixedWidthInteger>(_ value: T) {
        Swift.withUnsafeBytes(of: value.bigEndian) { append(contentsOf: $0) }
    }
}

final class Link {
    private let queue = DispatchQueue(label: "link")
    private let host: String
    private let port: UInt16
    private let token: String
    private let report: (String) -> Void
    private var connection: NWConnection?
    private var ready = false
    private let firstTry = Date()
    private var manifest: Manifest?
    private let decoder = Decoder()
    private var lastSeq: UInt64?
    private var decodedLast = false
    private var units = 0
    private var decoded = 0
    private var notices = 0

    init(host: String, port: UInt16, token: String, report: @escaping (String) -> Void) {
        self.host = host
        self.port = port
        self.token = token
        self.report = report
    }

    func start() { queue.async { self.connect() } }

    private func connect() {
        let tcp = NWProtocolTCP.Options()
        // Echoes are small: with Nagle on, each would wait for the ACK of the last, which comes back over the
        // throttled direction behind the video.
        tcp.noDelay = true
        let connection = NWConnection(host: NWEndpoint.Host(host), port: NWEndpoint.Port(rawValue: port)!,
                                      using: NWParameters(tls: nil, tcp: tcp))
        connection.stateUpdateHandler = { [weak self] state in self?.changed(state) }
        self.connection = connection
        connection.start(queue: queue)
    }

    private func changed(_ state: NWConnection.State) {
        switch state {
        case .ready:
            ready = true
            report("connected")
            send(Data((token + "\n").utf8))
            readMessage()
        case .waiting(let error), .failed(let error):
            // Before the first connect, a refusal is most likely the Local Network permission still being asked.
            guard !ready else { return lost("connection \(state): \(error)") }
            guard Date().timeIntervalSince(firstTry) < 120 else { return lost("no connection in 120 s: \(error)") }
            report("waiting for the Mac (\(error)); accept Local Network access if asked")
            connection?.cancel()
            queue.asyncAfter(deadline: .now() + 2) { self.connect() }
        default:
            break
        }
    }

    private func lost(_ why: String) {
        print("link: \(why)")
        report(why)
        connection?.cancel()
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { exit(1) }
    }

    private func receive(_ count: Int, then: @escaping (Data) -> Void) {
        guard count > 0 else { return then(Data()) }
        connection!.receive(minimumIncompleteLength: count, maximumLength: count) { [weak self] data, _, _, error in
            guard let self else { return }
            guard let data, data.count == count, error == nil else {
                return self.lost("read of \(count) bytes ended: \(String(describing: error))")
            }
            then(data)
        }
    }

    private func readMessage() {
        receive(5) { head in
            let raw = head[head.startIndex]
            let length = Int(head.bigEndian(UInt32.self, at: 1))
            self.receive(length) { body in
                guard let kind = Kind(rawValue: raw) else { return self.lost("unknown message kind \(raw)") }
                if self.handle(kind, body) { self.readMessage() }
            }
        }
    }

    /// Handles one message from the Mac; false once the run has ended.
    private func handle(_ kind: Kind, _ body: Data) -> Bool {
        switch kind {
        case .hello:
            do {
                manifest = try JSONDecoder().decode(Manifest.self, from: body)
            } catch {
                lost("hello: \(error)")
                return false
            }
        case .unit:
            let received = phoneNow()
            let seq = body.bigEndian(UInt64.self, at: 0)
            let keyframe = body[body.startIndex + 10] != 0
            decode(seq: seq, keyframe: keyframe, data: body.subdata(in: (body.startIndex + 11)..<body.endIndex), received: received)
        case .notice:
            notices += 1
            decodedLast = false
            var reply = Data()
            reply.appendBigEndian(body.bigEndian(UInt64.self, at: 0))
            reply.appendBigEndian(phoneNow())
            send(message(.heard, reply))
        case .ping:
            var reply = Data()
            reply.appendBigEndian(body.bigEndian(UInt32.self, at: 0))
            reply.appendBigEndian(phoneNow())
            send(message(.pong, reply))
        case .end:
            report("run over: \(units) units, \(decoded) decoded, \(notices) catching up")
            connection?.cancel()
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { exit(0) }
            return false
        case .echo, .pong, .heard:
            lost("the Mac sent a phone's message kind \(kind)")
            return false
        }
        return true
    }

    /// Decodes a keyframe always, and a P-frame only right after the unit before it decoded (decision 11).
    private func decode(seq: UInt64, keyframe: Bool, data: Data, received: UInt64) {
        guard let manifest else { return lost("a unit came before the hello") }
        units += 1
        let follows = decodedLast && lastSeq.map { $0 + 1 == seq } ?? false
        lastSeq = seq
        guard keyframe || follows else {
            decodedLast = false
            return echo(seq: seq, marker: EchoMarker.notDecoded, received: received, decodedAt: received)
        }
        var marker = EchoMarker.decodeError
        var decodedAt = phoneNow()
        decodedLast = false
        do {
            let result = try decoder.decode(try splitAnnexB(data, frame: Int(seq)), index: Int(seq), fps: manifest.fps)
            decodedAt = phoneNow()
            if result.status == noErr, let image = result.image {
                decodedLast = true
                decoded += 1
                switch readMarker(image, manifest: manifest) {
                case .index(let index): marker = Int32(index)
                case .corrupt: marker = EchoMarker.corrupt
                case .unread: marker = EchoMarker.unread
                }
            }
        } catch {
            print("link: unit \(seq): \(error)")
        }
        echo(seq: seq, marker: marker, received: received, decodedAt: decodedAt)
        if units % 30 == 0 { report("\(units) units, \(decoded) decoded, \(notices) catching up") }
    }

    private func echo(seq: UInt64, marker: Int32, received: UInt64, decodedAt: UInt64) {
        var body = Data()
        body.appendBigEndian(seq)
        body.appendBigEndian(marker)
        body.appendBigEndian(received)
        body.appendBigEndian(decodedAt)
        send(message(.echo, body))
    }

    private func message(_ kind: Kind, _ body: Data) -> Data {
        var data = Data([kind.rawValue])
        data.appendBigEndian(UInt32(body.count))
        return data + body
    }

    private func send(_ data: Data) {
        connection?.send(content: data, completion: .contentProcessed { [weak self] error in
            if let error { self?.lost("send failed: \(error)") }
        })
    }
}
