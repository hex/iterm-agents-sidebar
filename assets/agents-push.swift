// ABOUTME: Seals each phone's notice and sends the batch to APNs with one provider token.
// ABOUTME: Reads one request from stdin. --offline returns the sealed payloads without sending.
import CryptoKit
import Foundation

typealias Object = [String: Any]

struct InvalidField: Error {
    let name: String
    init(_ name: String) { self.name = name }
}

func fields(_ value: Any?, _ name: String, _ expected: Set<String>) throws -> Object {
    guard let object = value as? Object else { throw InvalidField(name) }
    if let unknown = object.keys.first(where: { !expected.contains($0) }) {
        throw InvalidField(unknown)
    }
    if let missing = expected.first(where: { object[$0] == nil }) {
        throw InvalidField(missing)
    }
    return object
}

func string(_ object: Object, _ name: String) throws -> String {
    guard let value = object[name] as? String else { throw InvalidField(name) }
    return value
}

func isASCIIHex(_ value: String) -> Bool {
    value.allSatisfy(\.isASCII) && value.allSatisfy(\.isHexDigit)
}

func integer(_ object: Object, _ name: String) throws -> Int {
    // Foundation also bridges JSON booleans to Int.
    guard let number = object[name] as? NSNumber,
          ["i", "q", "s", "l"].contains(String(cString: number.objCType)),
          let value = number as? Int else { throw InvalidField(name) }
    return value
}

func json(_ object: Object) throws -> Data {
    try JSONSerialization.data(withJSONObject: object, options: .withoutEscapingSlashes)
}

func jwtPart(_ data: Data) -> String {
    data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
}

struct Token {
    let jwt: String
    let made: Int
    var object: Object { ["jwt": jwt, "made": made] }

    init(_ request: Object) throws {
        let path = try string(request, "key")
        let kid = try string(request, "key_id")
        let team = try string(request, "team_id")
        if !(request["token"] is NSNull) {
            let token = try fields(request["token"], "token", ["jwt", "made"])
            jwt = try string(token, "jwt")
            made = try integer(token, "made")
            guard !jwt.contains(where: \.isNewline) else { throw InvalidField("jwt") }
            return
        }
        made = Int(Date().timeIntervalSince1970)
        let header = try jwtPart(json(["alg": "ES256", "kid": kid]))
        let claims = try jwtPart(json(["iss": team, "iat": made]))
        let unsigned = header + "." + claims
        do {
            let key = try P256.Signing.PrivateKey(pemRepresentation:
                String(contentsOfFile: path, encoding: .utf8))
            let signature = try key.signature(for: Data(unsigned.utf8))
            jwt = unsigned + "." + jwtPart(signature.rawRepresentation)
        } catch {
            throw InvalidField("key")
        }
    }
}

struct Notice {
    let object: Object
    let text: String

    init(_ value: Any?) throws {
        object = try fields(value, "notice", ["notice", "kind", "session", "question", "title", "text", "buttons"])
        let kind = try string(object, "kind")
        guard kind == "asks" || kind == "finished" else { throw InvalidField("kind") }
        if kind == "finished", !(object["question"] is NSNull) { throw InvalidField("question") }
        for name in ["notice", "question"] {
            if name == "question", object[name] is NSNull { continue }
            let id = try string(object, name)
            guard id.count == 32, isASCIIHex(id) else { throw InvalidField(name) }
        }
        _ = try string(object, "session")
        _ = try string(object, "title")
        text = try string(object, "text")
        guard let buttons = object["buttons"] as? [Object], buttons.count <= 4 else {
            throw InvalidField("buttons")
        }
        if kind == "finished", !buttons.isEmpty { throw InvalidField("buttons") }
        for item in buttons {
            let button = try fields(item, "buttons", ["pick", "label"])
            _ = try string(button, "label")
            if let pick = button["pick"] as? String {
                guard pick == "yes" || pick == "no" else { throw InvalidField("pick") }
            } else if !(1...4).contains(try integer(button, "pick")) {
                throw InvalidField("pick")
            }
        }
    }

    func payload(for key: P256.KeyAgreement.PublicKey) throws -> Data {
        func seal(_ prefix: String) throws -> Data {
            var notice = object
            notice["text"] = prefix
            var sender = try HPKE.Sender(recipientKey: key, ciphersuite: .P256_SHA256_AES_GCM_256,
                                         info: Data("agents-sidebar notice 1".utf8))
            let ciphertext = try sender.seal(json(notice))
            let aps: Object = ["alert": ["title": "Agents Sidebar", "body": "A session needs you"],
                               "mutable-content": 1, "sound": "default"]
            return try json(["aps": aps, "sealed": (sender.encapsulatedKey + ciphertext).base64EncodedString()])
        }

        let full = try seal(text)
        if full.count <= 4096 { return full }
        // Unescaped base64 has a fixed length for each plaintext size.
        var best = try seal("")
        guard best.count <= 4096 else { throw DeliveryFailure.tooLarge }
        var low = 0
        var high = text.count
        while low < high {
            let mid = (low + high) / 2
            let candidate = try seal(String(text.prefix(mid)) + "…")
            if candidate.count <= 4096 {
                best = candidate
                low = mid + 1
            } else {
                high = mid
            }
        }
        return best
    }
}

enum DeliveryFailure: String, Error {
    case tooLarge = "PayloadTooLarge"
    case sealing = "SealingFailed"
}

struct Push {
    let pairing: String
    let device: String
    let topic: String
    let collapse: String
    let key: P256.KeyAgreement.PublicKey
    let notice: Notice

    init(_ value: Object) throws {
        let push = try fields(value, "pushes", ["pairing", "device_token", "topic", "collapse_id", "seal_to", "notice"])
        pairing = try string(push, "pairing")
        device = try string(push, "device_token")
        guard !device.isEmpty, isASCIIHex(device) else {
            throw InvalidField("device_token")
        }
        topic = try string(push, "topic")
        collapse = try string(push, "collapse_id")
        guard !topic.contains(where: \.isNewline) else { throw InvalidField("topic") }
        guard collapse.count <= 64, !collapse.contains(where: \.isNewline) else { throw InvalidField("collapse_id") }
        let encoded = try string(push, "seal_to")
        guard let data = Data(base64Encoded: encoded), data.base64EncodedString() == encoded,
              let recipient = try? P256.KeyAgreement.PublicKey(x963Representation: data) else {
            throw InvalidField("seal_to")
        }
        key = recipient
        notice = try Notice(push["notice"])
    }
}

struct Receipt {
    let pairing: String
    let status: Int
    let reason: String?

    var object: Object {
        ["pairing": pairing, "status": status, "reason": reason ?? NSNull() as Any]
    }
}

final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

func post(_ request: URLRequest, pairing: String, session: URLSession) async -> Receipt {
    struct Refusal: Decodable { let reason: String }
    do {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        let reason = try? JSONDecoder().decode(Refusal.self, from: data).reason
        return Receipt(pairing: pairing, status: http.statusCode,
                       reason: http.statusCode == 200 ? nil : reason ?? "Unknown APNs error")
    } catch {
        // URL errors can include the device token in the failing URL.
        return Receipt(pairing: pairing, status: 0, reason: "Network error \((error as NSError).code)")
    }
}

func run() async throws -> Object {
    let args = CommandLine.arguments.dropFirst()
    guard args.isEmpty || args.elementsEqual(["--offline"]) else { throw InvalidField("arguments") }
    let offline = !args.isEmpty
    let input = try JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile())
    let batch = try fields(input, "request", ["environment", "key", "key_id", "team_id", "token", "pushes"])
    let host: String
    switch try string(batch, "environment") {
    case "sandbox": host = "api.sandbox.push.apple.com"
    case "production": host = "api.push.apple.com"
    default: throw InvalidField("environment")
    }
    guard let items = batch["pushes"] as? [Object] else { throw InvalidField("pushes") }
    let pushes = try items.map(Push.init)
    let token = try Token(batch)
    let expiration = String(Int(Date().timeIntervalSince1970) + 12 * 3600)
    var payloads: [Object] = []
    var requests: [(String, URLRequest)] = []
    var results: [Receipt] = []
    for push in pushes {
        let body: Data
        do {
            body = try push.notice.payload(for: push.key)
        } catch {
            let failure = error as? DeliveryFailure ?? .sealing
            let receipt = Receipt(pairing: push.pairing, status: 0, reason: failure.rawValue)
            if offline { payloads.append(receipt.object) } else { results.append(receipt) }
            continue
        }
        if offline {
            payloads.append(["pairing": push.pairing, "payload": try JSONSerialization.jsonObject(with: body)])
            continue
        }
        guard let url = URL(string: "https://\(host)/3/device/\(push.device)") else {
            throw InvalidField("device_token")
        }
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.httpBody = body
        request.allHTTPHeaderFields = [
            "authorization": "bearer " + token.jwt, "content-type": "application/json",
            "apns-topic": push.topic, "apns-collapse-id": push.collapse,
            "apns-push-type": "alert", "apns-priority": "10", "apns-expiration": expiration
        ]
        requests.append((push.pairing, request))
    }
    if offline { return ["token": token.object, "payloads": payloads] }

    let config = URLSessionConfiguration.ephemeral
    config.timeoutIntervalForResource = 15
    let session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    await withTaskGroup(of: Receipt.self) { group in
        for (pairing, request) in requests {
            group.addTask { await post(request, pairing: pairing, session: session) }
        }
        for await receipt in group { results.append(receipt) }
    }
    return ["token": token.object, "results": results.map(\.object)]
}

do {
    let response = try await run()
    FileHandle.standardOutput.write(try json(response) + Data([10]))
} catch {
    let field = (error as? InvalidField)?.name ?? "request"
    let name = field.filter { !$0.isNewline && !$0.isWhitespace && !$0.isASCII || $0.isLetter || $0.isNumber || "_-.".contains($0) }
    FileHandle.standardError.write(Data("invalid field: \(name)\n".utf8))
    exit(2)
}
