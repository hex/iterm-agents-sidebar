// ABOUTME: Opens closing HTTP, live WebSocket and terminal byte-stream connections pinned to the Mac's QR key.
import Foundation
import Network
import PhonePairing
import Security

/// One connection to one of the Mac's candidates: MacDial makes it ready, then it carries one HTTP request, the
/// live stream, or a terminal's bytes both ways.
final class MacConnection: MacDialConnection, @unchecked Sendable {
    private static let maximumMessageBytes = 8 * 1024 * 1024

    // The verify block, connection callbacks and all mutable transfer state share this queue.
    private let queue = DispatchQueue(label: "agents-sidebar.phone.connection")
    private let pinResult = PinResult()
    private let connection: NWConnection
    private var readiness: CheckedContinuation<Void, any Error>?
    /// A failure that came while nothing waited on the connection, for the request or stream that follows.
    private var failure: (any Error)?
    private var continuation: CheckedContinuation<HTTPReply, any Error>?
    private var completion: Result<HTTPReply, any Error>?
    private var handshook = false
    private var response = Data()
    private var liveStopped = false
    private var liveStream: LiveContinuation?
    private var byteStream: ByteContinuation?
    private var bytesStopped = false

    private typealias LiveContinuation = AsyncThrowingStream<String, any Error>.Continuation
    private typealias ByteContinuation = AsyncThrowingStream<Data, any Error>.Continuation

    // The verify block writes this value before handing its decision to Network.framework.
    private final class PinResult: @unchecked Sendable {
        var check: MacKeyCheck?
    }

    static func pairing(_ link: PairingLink, at candidate: MacCandidate) throws -> MacConnection {
        try MacConnection(candidate: candidate, port: link.pairingPort, pin: link.macKey, identity: nil)
    }

    static func panel(_ endpoint: PanelEndpoint, at candidate: MacCandidate,
                      identity: sec_identity_t) throws -> MacConnection {
        try MacConnection(candidate: candidate, port: endpoint.port, pin: endpoint.macKey, identity: identity)
    }

    static func live(_ endpoint: PanelEndpoint, at candidate: MacCandidate,
                     identity: sec_identity_t) throws -> MacConnection {
        let text = "wss://\(candidate.host):\(endpoint.port)/live"
        guard let url = URL(string: text) else { throw MacConnectionError.invalidLiveURL(text) }
        return try MacConnection(candidate: candidate, port: endpoint.port, pin: endpoint.macKey,
                                 identity: identity, liveURL: url)
    }

    private init(candidate: MacCandidate, port: UInt16, pin: MacKeyPin, identity: sec_identity_t?,
                 liveURL: URL? = nil) throws {
        guard let portNumber = NWEndpoint.Port(rawValue: port) else { throw MacConnectionError.invalidPort(port) }
        let tls = NWProtocolTLS.Options()
        let security = tls.securityProtocolOptions
        sec_protocol_options_set_min_tls_protocol_version(security, .TLSv13)
        sec_protocol_options_set_max_tls_protocol_version(security, .TLSv13)
        sec_protocol_options_set_tls_tickets_enabled(security, false)
        sec_protocol_options_set_tls_resumption_enabled(security, false)
        sec_protocol_options_set_peer_authentication_required(security, true)
        if let identity { sec_protocol_options_set_local_identity(security, identity) }
        sec_protocol_options_set_verify_block(security, { [pinResult] metadata, _, complete in
            var leaf: SecCertificate?
            sec_protocol_metadata_access_peer_certificate_chain(metadata) { certificate in
                if leaf == nil { leaf = sec_certificate_copy_ref(certificate).takeRetainedValue() }
            }
            let check = leaf.map { pin.check(leafDER: Array(SecCertificateCopyData($0) as Data)) } ?? .notACertificate
            pinResult.check = check
            complete(check == .matches)
        }, queue)
        let parameters = NWParameters(tls: tls, tcp: NWProtocolTCP.Options())
        // IPv4 only (Settled questions, IPv6): the hostname's IPv6 answers are never dialled.
        if let ip = parameters.defaultProtocolStack.internetProtocol as? NWProtocolIP.Options {
            ip.version = .v4
        }
        if let liveURL {
            let webSocket = NWProtocolWebSocket.Options()
            webSocket.autoReplyPing = true
            webSocket.maximumMessageSize = Self.maximumMessageBytes
            parameters.defaultProtocolStack.applicationProtocols.insert(webSocket, at: 0)
            connection = NWConnection(to: .url(liveURL), using: parameters)
        } else if case let .bonjour(instance) = candidate {
            // Resolved by mDNS, to an IPv4 address only, as the hostname is.
            connection = NWConnection(to: .service(name: instance.name, type: BonjourInstance.serviceType,
                                                   domain: BonjourInstance.domain, interface: nil), using: parameters)
        } else {
            connection = NWConnection(host: NWEndpoint.Host(candidate.host), port: portNumber, using: parameters)
        }
    }

    /// The remote IPv4 address and port of the ready connection's path, nil when it has none: for a Bonjour instance,
    /// where mDNS resolved it.
    var resolved: ResolvedEndpoint? {
        let remote = queue.sync { connection.currentPath?.remoteEndpoint }
        guard case let .hostPort(host: .ipv4(address), port: port) = remote,
              let dotted = DottedIPv4(bytes: address.rawValue) else { return nil }
        return ResolvedEndpoint(address: dotted, port: port.rawValue)
    }

    /// Starts the connection and returns once it is ready, its key pin matched, within the limit MacDial gives it. A
    /// refused connection throws MacDialRefused, and one iOS refuses by Local Network policy MacDialPolicyRefused.
    func ready() async throws {
        do {
            try await handshake()
        } catch MacConnectionError.connectionRefused {
            throw MacDialRefused()
        } catch MacConnectionError.localNetworkDenied {
            throw MacDialPolicyRefused()
        }
    }

    private func handshake() async throws {
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (readiness: CheckedContinuation<Void, any Error>) in
                queue.async { [self] in
                    if let failure = self.failure {
                        readiness.resume(throwing: failure)
                        return
                    }
                    self.readiness = readiness
                    self.connection.stateUpdateHandler = { [weak self] state in self?.changed(to: state) }
                    self.connection.start(queue: self.queue)
                }
            }
        } onCancel: {
            // A cancellation ends only a wait that is still under way. MacDial cancels the wait as its limit runs out,
            // and a handshake done by then is ready, which it hands on to carry a request: failing it here would
            // cancel a connection MacDial calls ready. A ready connection is ended by close() alone.
            queue.async { [self] in
                guard !handshook else { return }
                fail(CancellationError())
            }
        }
    }

    func close() {
        queue.async { self.fail(CancellationError()) }
    }

    private func changed(to state: NWConnection.State) {
        switch state {
        case .ready:
            guard !handshook else { return }
            guard pinResult.check == .matches else {
                fail(MacConnectionError.verificationMissing)
                return
            }
            handshook = true
            readiness?.resume()
            readiness = nil
        case let .failed(error):
            fail(connectionError(error))
        case let .waiting(error):
            waited(error)
        case .cancelled:
            fail(CancellationError())
        default:
            break
        }
    }

    /// Network.framework's `.waiting`: before the connection is ready, a refusal, a key that is not the Mac's and iOS's
    /// Local Network denial end the dial at once, and anything else, the Local Network prompt still on screen included,
    /// is waited through until MacDial's limit ends the dial (decision 18). Once ready, it ends the connection as a
    /// failure does. What a denial looks like on an iPhone is unmeasured (§5, item 11): it is read from the path's
    /// `unsatisfiedReason`.
    private func waited(_ error: NWError) {
        let reads: MacDialWaiting.Reading = switch connectionError(error) {
        case .connectionRefused: .refused
        case .anotherKey: .anotherKey
        case .invalidLeaf: .invalidLeaf
        default: .other
        }
        let verdict = MacDialWaiting(handshook: handshook,
                                     localNetworkDenied: connection.currentPath?.unsatisfiedReason == .localNetworkDenied,
                                     reads: reads)
        switch verdict {
        case .waitOn: break
        case .end(.asTheErrorReads): fail(connectionError(error))
        case .end(.localNetworkDenied): fail(MacConnectionError.localNetworkDenied)
        case .end(.refused): fail(MacConnectionError.connectionRefused)
        case .end(.anotherKey): fail(MacConnectionError.anotherKey)
        case .end(.invalidLeaf): fail(MacConnectionError.invalidLeaf)
        }
    }

    /// Ends the connection with `error`, handed to what waits on it: the dial, the request or the live stream, else
    /// kept for the one that follows.
    private func fail(_ error: any Error) {
        if let readiness {
            self.readiness = nil
            stop(keeping: error)
            readiness.resume(throwing: error)
        } else if continuation != nil {
            if let error = error as? MacConnectionError { finishHTTPFailure(error) } else { finish(.failure(error)) }
        } else if let liveStream {
            finishLive(liveStream, throwing: error is CancellationError ? nil : error)
        } else if let byteStream {
            finishBytes(byteStream, throwing: error is CancellationError ? nil : error)
        } else {
            stop(keeping: error)
        }
    }

    private func stop(keeping error: any Error) {
        if failure == nil { failure = error }
        connection.stateUpdateHandler = nil
        connection.cancel()
    }

    /// Sends one request on the ready connection and reads the reply, within `timeout` from now. `written`, where
    /// given, hears the bytes of the request written so far and its whole size after each part goes.
    func reply(to request: Data, within timeout: Duration,
               written: (@Sendable (Int, Int) -> Void)? = nil) async throws -> HTTPReply {
        try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                queue.async {
                    if let completion = self.completion {
                        continuation.resume(with: completion)
                        return
                    }
                    precondition(self.continuation == nil, "Each connection carries one HTTP request")
                    if let failure = self.failure {
                        self.completion = .failure(failure)
                        continuation.resume(throwing: failure)
                        return
                    }
                    precondition(self.handshook, "A request goes on a connection MacDial made ready")
                    self.continuation = continuation
                    self.start(request, within: timeout, written: written)
                }
            }
        } onCancel: {
            queue.async { self.finish(.failure(CancellationError())) }
        }
    }

    private func start(_ request: Data, within timeout: Duration, written: (@Sendable (Int, Int) -> Void)?) {
        let (seconds, attoseconds) = timeout.components
        let delay = Double(seconds) + Double(attoseconds) / 1e18
        queue.asyncAfter(deadline: .now() + max(0, delay)) { [weak self] in
            self?.finishHTTPFailure(.timedOut)
        }
        write(Data(request), from: 0, written: written)
    }

    /// The most bytes handed to the connection at once, so a large request reports its progress as it goes.
    private static let writtenAtOnce = 64 * 1024

    /// Sends `request` from byte `start` a part at a time, each once the one before it was processed, then reads the
    /// reply.
    private func write(_ request: Data, from start: Int, written: (@Sendable (Int, Int) -> Void)?) {
        let end = min(start + Self.writtenAtOnce, request.count)
        connection.send(content: request.subdata(in: start..<end), completion: .contentProcessed { [weak self] error in
            guard let self, completion == nil else { return }
            if let error {
                finishHTTPFailure(connectionError(error))
                return
            }
            written?(end, request.count)
            if end < request.count { write(request, from: end, written: written) } else { receive() }
        })
    }

    private func receive() {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 64 * 1024) { [weak self] data, _, isComplete, error in
            guard let self, completion == nil else { return }
            if let data { response.append(data) }
            guard response.count <= Self.maximumMessageBytes else {
                finish(.failure(MacConnectionError.responseTooLarge(response.count)))
                return
            }
            if let error {
                finishHTTPFailure(connectionError(error))
            } else if isComplete {
                if response.isEmpty {
                    finish(.failure(MacConnectionError.closedBeforeReply))
                } else {
                    finish(Result { try HTTPReply.parse(response) })
                }
            } else {
                receive()
            }
        }
    }

    private func connectionError(_ error: NWError) -> MacConnectionError {
        switch pinResult.check {
        case .anotherKey: return .anotherKey
        case .notACertificate: return .invalidLeaf
        default:
            if !handshook, case .posix(.ECONNREFUSED) = error {
                return .connectionRefused
            }
            if handshook && response.isEmpty {
                switch error {
                case .posix(.ECONNRESET), .posix(.EPIPE),
                     .tls(errSSLClosedGraceful), .tls(errSSLClosedAbort), .tls(errSSLClosedNoNotify):
                    return .closedBeforeReply
                default: break
                }
            }
            return .network("\(error)")
        }
    }

    private func finishHTTPFailure(_ error: MacConnectionError) {
        if response.isEmpty {
            finish(.failure(error))
        } else {
            finish(.failure(MacConnectionError.interruptedReply(bytes: response.count, reason: error.localizedDescription)))
        }
    }

    private func finish(_ result: Result<HTTPReply, any Error>) {
        guard completion == nil else { return }
        completion = result
        connection.stateUpdateHandler = nil
        connection.cancel()
        continuation?.resume(with: result)
        continuation = nil
    }

    func liveMessages() -> AsyncThrowingStream<String, any Error> {
        AsyncThrowingStream { stream in
            stream.onTermination = { [weak self] _ in self?.cancelLive() }
            queue.async {
                guard !self.liveStopped else {
                    stream.finish()
                    return
                }
                self.liveStream = stream
                self.startLive(stream)
            }
        }
    }

    func cancelLive() {
        queue.async {
            if let stream = self.liveStream {
                self.finishLive(stream, throwing: nil)
            } else {
                self.stopLive()
            }
        }
    }

    private func startLive(_ stream: LiveContinuation) {
        if let failure {
            finishLive(stream, throwing: failure is CancellationError ? nil : failure)
            return
        }
        precondition(handshook, "The live stream opens on a connection MacDial made ready")
        receiveLive(stream)
    }

    private func receiveLive(_ stream: LiveContinuation) {
        connection.receiveMessage { [weak self] contents, context, isComplete, error in
            guard let self, !liveStopped else { return }
            if let error {
                finishLive(stream, throwing: connectionError(error))
                return
            }
            guard let metadata = context?.protocolMetadata(definition: NWProtocolWebSocket.definition)
                    as? NWProtocolWebSocket.Metadata else {
                let failure = isComplete && contents == nil ? nil : MacConnectionError.unexpectedLiveMessage("no opcode")
                finishLive(stream, throwing: failure)
                return
            }
            switch metadata.opcode {
            case .close:
                finishLive(stream, throwing: nil)
            case .text:
                let bytes = contents ?? Data()
                guard let message = String(data: bytes, encoding: .utf8) else {
                    finishLive(stream, throwing: MacConnectionError.unexpectedLiveMessage("\(bytes.count) bytes, invalid UTF-8"))
                    return
                }
                stream.yield(message)
                receiveLive(stream)
            case .ping, .pong:
                receiveLive(stream)
            default:
                finishLive(stream, throwing: MacConnectionError.unexpectedLiveMessage("\(metadata.opcode)"))
            }
        }
    }

    private func finishLive(_ stream: LiveContinuation, throwing error: (any Error)?) {
        stopLive()
        stream.finish(throwing: error)
    }

    private func stopLive() {
        guard !liveStopped else { return }
        liveStopped = true
        liveStream = nil
        connection.stateUpdateHandler = nil
        connection.cancel()
    }

    /// What the ready connection reads, as it comes, until the Mac closes it (the stream finishes) or it fails (the
    /// stream throws). Ending the iteration cancels the connection. A terminal's socket rides on it, its WebSocket
    /// spoken by TerminalConversation, so a refused upgrade's body can be read.
    func bytes() -> AsyncThrowingStream<Data, any Error> {
        AsyncThrowingStream { stream in
            stream.onTermination = { [weak self] _ in self?.queue.async { self?.stopBytes() } }
            queue.async {
                guard !self.bytesStopped else {
                    stream.finish()
                    return
                }
                if let failure = self.failure {
                    self.finishBytes(stream, throwing: failure is CancellationError ? nil : failure)
                    return
                }
                precondition(self.handshook, "A byte stream opens on a connection MacDial made ready")
                self.byteStream = stream
                self.receiveBytes(stream)
            }
        }
    }

    /// Writes `data` after everything written before it; a write that fails ends the byte stream with its error.
    func write(_ data: Data) {
        queue.async {
            guard !self.bytesStopped else { return }
            self.connection.send(content: data, completion: .contentProcessed { [weak self] error in
                guard let self, let error, let stream = byteStream else { return }
                finishBytes(stream, throwing: connectionError(error))
            })
        }
    }

    /// Closes the connection once everything written before has gone, as a terminal's last close frame needs.
    func closeAfterWrites() {
        queue.async {
            guard !self.bytesStopped else { return }
            self.connection.send(content: nil, contentContext: .finalMessage, isComplete: true,
                                 completion: .contentProcessed { [weak self] _ in
                guard let self else { return }
                if let stream = byteStream { finishBytes(stream, throwing: nil) } else { stopBytes() }
            })
        }
    }

    private func receiveBytes(_ stream: ByteContinuation) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 64 * 1024) { [weak self] data, _, isComplete, error in
            guard let self, !bytesStopped else { return }
            if let data, !data.isEmpty { stream.yield(data) }
            if let error {
                finishBytes(stream, throwing: connectionError(error))
            } else if isComplete {
                finishBytes(stream, throwing: nil)
            } else {
                receiveBytes(stream)
            }
        }
    }

    private func finishBytes(_ stream: ByteContinuation, throwing error: (any Error)?) {
        stopBytes()
        stream.finish(throwing: error)
    }

    private func stopBytes() {
        guard !bytesStopped else { return }
        bytesStopped = true
        byteStream = nil
        connection.stateUpdateHandler = nil
        connection.cancel()
    }
}

/// The panel's Bonjour browse (MacDial.panel): the instance names NWBrowser sees for the Mac's service in local., each
/// time they change, until the search stops iterating, which cancels it. A browser that fails throws, and one that
/// mDNS refuses with kDNSServiceErr_PolicyDenied throws MacDialPolicyRefused: at once when it fails so, and when it
/// waits so only once `promptAnswered` says the Local Network prompt was answered, since a browser may wait so while
/// the prompt is still on screen. Any other wait waits on until the search's window ends it. That iOS reports a denied
/// browse as PolicyDenied is assumed, unmeasured on an iPhone (§5, item 11). Two denials read as no instance found,
/// and the look as Mac not found, not Local Network denied: one under a tailnet-only pairing, where no local dial ever
/// records the prompt answered, and one from a browser already waiting so when a dial records the answer, since the
/// handler sees only a change of state.
enum MacBrowser {
    /// kDNSServiceErr_PolicyDenied in dns_sd.h.
    private static let policyDenied: DNSServiceErrorType = -65570

    static func browse(promptAnswered: @escaping @Sendable () -> Bool) -> AsyncThrowingStream<[String], any Error> {
        AsyncThrowingStream { stream in
            let browser = NWBrowser(for: .bonjour(type: BonjourInstance.serviceType, domain: BonjourInstance.domain),
                                    using: NWParameters())
            browser.browseResultsChangedHandler = { results, _ in
                stream.yield(results.compactMap { result in
                    if case let .service(name, _, _, _) = result.endpoint { name } else { nil }
                })
            }
            browser.stateUpdateHandler = { state in
                switch state {
                case .failed(.dns(policyDenied)): stream.finish(throwing: MacDialPolicyRefused())
                case let .failed(error): stream.finish(throwing: error)
                case .waiting(.dns(policyDenied)) where promptAnswered(): stream.finish(throwing: MacDialPolicyRefused())
                case .cancelled: stream.finish()
                default: break
                }
            }
            stream.onTermination = { _ in browser.cancel() }
            browser.start(queue: DispatchQueue(label: "agents-sidebar.phone.browse"))
        }
    }
}
