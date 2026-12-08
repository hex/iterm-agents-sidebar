// ABOUTME: The terminal benchmark app: one screen that hosts either engine, its key bar and the automatic suite.
// ABOUTME: Launch arguments pick the mode: -suite runs every measurement, -keys <engine> serves the key UI test.
import SwiftUI

@main
struct TermBenchApp: App {
    var body: some Scene {
        WindowGroup {
            BenchScreen().ignoresSafeArea(.keyboard)
        }
    }
}

struct BenchScreen: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> BenchViewController { BenchViewController() }
    func updateUIViewController(_ controller: BenchViewController, context: Context) {}
}
