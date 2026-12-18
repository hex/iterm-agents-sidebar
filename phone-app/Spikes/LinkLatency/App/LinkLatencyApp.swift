// ABOUTME: The link latency spike's app: launched by run.sh with the sender's address, port and token, it runs one Link
// ABOUTME: and shows its state; it keeps the screen on, since iOS suspends a backgrounded app's sockets.
import SwiftUI
import UIKit

@main
struct LinkLatencyApp: App {
    @StateObject private var model = LinkModel()

    var body: some Scene {
        WindowGroup {
            Text(model.status)
                .font(.body.monospaced())
                .padding()
                .onAppear {
                    UIApplication.shared.isIdleTimerDisabled = true
                    model.start()
                }
        }
    }
}

final class LinkModel: ObservableObject {
    @Published var status = "starting"
    private var link: Link?

    func start() {
        guard link == nil else { return }
        let arguments = UserDefaults.standard
        guard let host = arguments.string(forKey: "host"), let port = arguments.string(forKey: "port").flatMap(UInt16.init),
              let token = arguments.string(forKey: "token") else {
            status = "launch with -host, -port and -token, as run.sh does"
            return
        }
        let link = Link(host: host, port: port, token: token) { [weak self] text in
            DispatchQueue.main.async { self?.status = text }
        }
        self.link = link
        link.start()
    }
}
