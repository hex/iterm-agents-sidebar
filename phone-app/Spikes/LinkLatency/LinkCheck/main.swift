// ABOUTME: Runs the app's Link on the Mac against sender.py, so the phone side's wire, decode and marker code has run
// ABOUTME: before the iPhone runs it; check_loopback.py builds it with swiftc from App/Link.swift and VideoDecode's files.
import Foundation

let arguments = UserDefaults.standard
guard let host = arguments.string(forKey: "host"), let port = arguments.string(forKey: "port").flatMap(UInt16.init),
      let token = arguments.string(forKey: "token") else {
    fatalError("usage: link-check -host <address> -port <port> -token <token>")
}
let link = Link(host: host, port: port, token: token) { print("link-check: \($0)") }
link.start()
dispatchMain()
