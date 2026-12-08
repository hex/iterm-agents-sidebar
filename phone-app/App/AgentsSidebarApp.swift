// ABOUTME: Presents the scan, pairing number and outcome, the lock, and the live panel in the iOS app.
import PhonePairing
import SwiftUI
import UIKit

@main
struct AgentsSidebarApp: App {
    @Environment(\.scenePhase) private var scenePhase
    @State private var flow: PairingFlow
    private let panelNow: Double?
    private let panelPick: PanelPick?
    private let panelTray: String?
    private let panelSettings: PanelSettings?
    private let panelActions: PanelActions?
    private let panelHold: String?

    init() {
        #if targetEnvironment(simulator)
        if let capture = CaptureRequest.fromLaunch() {
            let flow = PairingFlow(capturing: capture)
            _flow = State(initialValue: flow)
            panelNow = capture.now
            panelPick = capture.pick
            panelTray = capture.tray
            panelSettings = capture.settings
            panelHold = capture.hold
            let actions = PanelActions(panel: flow.panel)
            if let toast = capture.toast {
                let outcome = CaptureRequest.toast(toast)
                actions.show(PanelToast(id: 1, subject: "cache", action: "/compact", outcome: outcome),
                             retry: outcome?.kind == .notSent)
            }
            panelActions = actions
            return
        }
        #endif
        _flow = State(initialValue: PairingFlow())
        panelNow = nil
        panelPick = nil
        panelTray = nil
        panelSettings = nil
        panelActions = nil
        panelHold = nil
    }

    var body: some Scene {
        WindowGroup {
            screen
                .background {
                    TouchActivityMonitor(onTouch: flow.touched)
                        .frame(width: 0, height: 0)
                        .accessibilityHidden(true)
                }
                .onChange(of: scenePhase, initial: true) { _, phase in
                    let inactivityPhase: ForegroundInactivity.ScenePhase = switch phase {
                    case .active: .active
                    case .inactive: .inactive
                    case .background: .background
                    @unknown default: .inactive
                    }
                    UIApplication.shared.isIdleTimerDisabled = flow.sceneChanged(to: inactivityPhase)
                }
        }
    }

    @ViewBuilder private var screen: some View {
        switch flow.screen {
        case .panel:
            PanelScreen(panel: flow.panel, onScanAgain: flow.scanAgain, fixedNow: panelNow, initialPick: panelPick,
                        initialTray: panelTray, capturedSettings: panelSettings, actions: panelActions)
                .environment(\.panelHeldTile, panelHold)
        case .unlocking:
            NavigationStack {
                ProgressView("Unlocking mobile access…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .navigationTitle("Agents Sidebar")
                    .navigationBarTitleDisplayMode(.inline)
            }
        case .locked:
            let method = flow.unlockMethod
            LockScreen(title: "Mobile Access Locked", identifier: "pairing.outcome.locked",
                       detail: "Mobile access locked after five minutes without a touch.",
                       button: method.unlockTitle, symbol: method.symbol, action: flow.unlock)
        case let .unlockAgain(detail):
            let method = flow.unlockMethod
            LockScreen(title: "Unlock Mobile Access", identifier: "pairing.outcome.unlockAgain",
                       detail: detail, button: method.retryTitle, symbol: method.symbol, action: flow.unlock)
        case let .scan(notice):
            PairingSteps(step: 0) { ScanScreen(notice: notice, onCode: flow.scan) }
        case .connecting:
            PairingSteps(step: 1) {
                FillingScroll {
                    Spacer()
                    VStack(spacing: 18) {
                        ProgressView().controlSize(.large)
                        Text("Connecting to your Mac").font(.system(.title2, design: .rounded).weight(.bold))
                        Text("Requesting pairing and checking the Mac’s key")
                            .font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    }
                    .frame(maxWidth: .infinity)
                    Spacer()
                }
            }
        case let .confirm(number):
            PairingSteps(step: 1) { NumberScreen(number: number) }
        case let .scanAgain(detail):
            PairingSteps(step: 2) {
                PairingOutcome(title: "Pairing Didn’t Finish", identifier: "pairing.outcome.scanAgain",
                               detail: detail, action: flow.scanAgain)
            }
        }
    }
}

extension Color {
    /// The panel's one orange, page.html's waiting ring: the system orange of each appearance.
    static let panelOrange = Color(UIColor { traits in
        traits.userInterfaceStyle == .dark ? UIColor(red: 1, green: 0x9f / 255, blue: 0x0a / 255, alpha: 1)
            : UIColor(red: 1, green: 0x95 / 255, blue: 0, alpha: 1)
    })
}

/// The pairing screens' frame: the Scan, Confirm and Done strip over the step's own content.
private struct PairingSteps<Content: View>: View {
    let step: Int
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                ForEach(Array(["Scan", "Confirm", "Done"].enumerated()), id: \.offset) { index, name in
                    VStack(alignment: .leading, spacing: 6) {
                        Capsule().fill(index <= step ? Color.primary : Color(.tertiarySystemFill)).frame(height: 4)
                        Text(name).font(.caption.weight(.semibold))
                            .foregroundStyle(index == step ? .primary : .secondary)
                    }
                }
            }
            .padding(.top, 8)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Step \(step + 1) of 3")
            content
        }
        .frame(maxWidth: 520)
        .padding(.horizontal, 20)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(.systemGroupedBackground))
    }
}

/// A screen's content that scrolls once a large text size makes it taller than the screen, and fills the screen
/// otherwise, so its Spacers still centre it and push its button to the foot.
private struct FillingScroll<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        GeometryReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) { content }
                    .frame(maxWidth: .infinity, minHeight: proxy.size.height, alignment: .top)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
    }
}

private func pairingTitle(_ text: String) -> some View {
    Text(text).font(.system(.largeTitle, design: .rounded).weight(.bold)).accessibilityAddTraits(.isHeader)
}

/// A full-width button at the foot of a pairing screen.
private struct BottomButton: View {
    let title: String
    let symbol: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Label(title, systemImage: symbol)
                .font(.body.weight(.semibold))
                .foregroundStyle(Color(.systemBackground))
                .frame(maxWidth: .infinity, minHeight: 54)
                .background(Color.primary, in: .rect(cornerRadius: 16))
        }
        .buttonStyle(.plain)
        .padding(.bottom, 8)
    }
}

private struct NumberScreen: View {
    let number: String
    /// The digits and their boxes grow with the text size; a digit too wide for its box shrinks rather than clip.
    @ScaledMetric(relativeTo: .largeTitle) private var digitSize: CGFloat = 40
    @ScaledMetric(relativeTo: .largeTitle) private var boxHeight: CGFloat = 72

    var body: some View {
        FillingScroll { content }
    }

    @ViewBuilder private var content: some View {
        pairingTitle("Same number?").padding(.top, 28)
        Text("Check that your Mac shows these six digits, then press Allow there.")
            .font(.body).foregroundStyle(.secondary).padding(.top, 8)
        HStack(spacing: 8) {
            ForEach(Array(number.enumerated()), id: \.offset) { index, digit in
                Text(String(digit))
                    .font(.system(size: digitSize, weight: .semibold, design: .rounded))
                    .lineLimit(1)
                    .minimumScaleFactor(0.4)
                    .frame(maxWidth: .infinity, minHeight: boxHeight)
                    .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 14))
                    .padding(.leading, index == 3 ? 10 : 0)
            }
        }
        .padding(.top, 32)
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isStaticText)
        .accessibilityLabel(number.map(String.init).joined(separator: " "))
        .accessibilityIdentifier("pairing.number")
        HStack(spacing: 10) {
            ProgressView()
            Text("Waiting for your Mac").foregroundStyle(.secondary)
        }
        .padding(.top, 24)
        Spacer()
    }
}

/// A pairing that ended without a panel: what happened and the way back to the scanner.
private struct PairingOutcome: View {
    let title: String
    let identifier: String
    let detail: String
    let action: @MainActor () -> Void

    var body: some View {
        FillingScroll { content }
    }

    @ViewBuilder private var content: some View {
        Spacer()
        VStack(spacing: 14) {
            Image(systemName: "xmark")
                .font(.system(size: 38, weight: .semibold))
                .foregroundStyle(Color.panelOrange)
                .frame(width: 96, height: 96)
                .background(Color.panelOrange.opacity(0.14), in: .circle)
                .accessibilityHidden(true)
            Text(title)
                .font(.system(.title, design: .rounded).weight(.bold))
                .multilineTextAlignment(.center)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifier)
            Text(detail).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity)
        Spacer()
        BottomButton(title: "Scan again", symbol: "qrcode.viewfinder", action: action)
    }
}

/// The lock: the system's unavailable-content layout, with the one way back in.
private struct LockScreen: View {
    let title: String
    let identifier: String
    let detail: String
    let button: String
    let symbol: String
    let action: @MainActor () -> Void

    var body: some View {
        NavigationStack {
            FillingScroll {
                Spacer()
                lock
                Spacer()
            }
            .navigationTitle("Agents Sidebar")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    private var lock: some View {
        VStack(spacing: 12) {
            Image(systemName: "lock.fill")
                .font(.system(size: 44))
                .foregroundStyle(.secondary)
                .padding(.bottom, 8)
                .accessibilityHidden(true)
            Text(title)
                .font(.title2.weight(.bold))
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(identifier)
            Text(detail).font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
            Button(action: action) {
                Label(button, systemImage: symbol).frame(minHeight: 44)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .padding(.top, 8)
            .accessibilityIdentifier("pairing.unlock")
        }
        .padding(.horizontal, 32)
        .frame(maxWidth: .infinity)
    }
}

private struct ScanScreen: View {
    let notice: PairingFlow.ScanNotice?
    let onCode: @MainActor @Sendable (String) -> Void
    @State private var cameraError: String?
    #if targetEnvironment(simulator)
    @State private var pastedCode = ""
    #endif

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                pairingTitle("Pair this device").padding(.top, 28)
                Text("On your Mac, open Agents Sidebar settings and turn on Mobile access. Its code appears there.")
                    .font(.body).foregroundStyle(.secondary).padding(.top, 8)
                ZStack {
                    QRScanner(onCode: onCode, onError: { cameraError = $0 })
                        .accessibilityHidden(true)
                    if let cameraError {
                        Text(cameraError)
                            .foregroundStyle(.white)
                            .multilineTextAlignment(.center)
                            .padding(24)
                    }
                }
                .aspectRatio(1, contentMode: .fit)
                .frame(maxWidth: .infinity)
                .background(.black)
                .clipShape(.rect(cornerRadius: 28))
                .padding(.top, 24)
                if case let .linkRefused(refusal) = notice {
                    Label(message(for: refusal), systemImage: "exclamationmark.circle")
                        .foregroundStyle(.red)
                        .padding(.top, 12)
                        .accessibilityAddTraits(.updatesFrequently)
                        .accessibilityIdentifier("pairing.scanRefusal")
                }
                #if targetEnvironment(simulator)
                PairingLinkField(text: $pastedCode)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .padding(.horizontal, 12)
                    .background(.quaternary, in: .rect(cornerRadius: 10))
                    .padding(.top, 16)
                Button {
                    onCode(pastedCode)
                } label: {
                    Text("Use pairing code")
                        .font(.body.weight(.semibold))
                        .frame(maxWidth: .infinity, minHeight: 54)
                }
                .buttonStyle(.borderedProminent)
                .tint(.primary)
                .buttonBorderShape(.roundedRectangle(radius: 16))
                .disabled(pastedCode.isEmpty)
                .padding(.top, 12)
                .accessibilityIdentifier("pairing.useCode")
                #endif
            }
            .padding(.bottom, 20)
        }
        .scrollBounceBehavior(.basedOnSize)
    }

    private func message(for refusal: PairingLinkRefusal) -> String {
        switch refusal {
        case .notAPairingLink: "This QR code is not an Agents Sidebar pairing link."
        case .malformedField: "The pairing link contains a malformed field."
        case .unknownField: "The pairing link contains an unknown field."
        case let .repeatedField(field): "The pairing link repeats the \(field.rawValue) field."
        case let .missingField(field): "The pairing link is missing the \(field.rawValue) field."
        case .versionOne:
            "This QR code comes from an older Agents Sidebar on your Mac. Update Agents Sidebar on the Mac, then scan its new code."
        case .unsupportedVersion: "This app does not support the pairing link’s version."
        case .localAndHostnameApart: "The pairing link carries the Mac’s local address without its hostname, or the other way round."
        case .noAddress: "The pairing link carries no Mac address."
        case let .addressNotDottedIPv4(field): "The \(field.rawValue) address in the pairing link is not an IPv4 address."
        case let .addressNoMacListensOn(field):
            "The \(field.rawValue) address in the pairing link is not one a Mac listens on."
        case .hostnameNotLocal: "The Mac hostname in the pairing link is not a .local hostname."
        case let .portNotIn1025To65535(field): "The \(field.rawValue) port is outside 1025–65535."
        case let .notBase64url(field): "The \(field.rawValue) field contains invalid base64url text."
        case let .wrongDecodedLength(field): "The \(field.rawValue) field has the wrong length."
        }
    }
}

#if targetEnvironment(simulator)
private struct PairingLinkField: UIViewRepresentable {
    @Binding var text: String

    func makeUIView(context: Context) -> UITextField {
        let field = UITextField()
        field.placeholder = "Paste pairing QR text"
        field.accessibilityIdentifier = "pairing.paste"
        field.font = .preferredFont(forTextStyle: .body)
        field.adjustsFontForContentSizeCategory = true
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        field.keyboardType = .asciiCapable
        field.textContentType = .URL
        field.autocapitalizationType = .none
        field.autocorrectionType = .no
        field.spellCheckingType = .no
        field.smartQuotesType = .no
        field.smartDashesType = .no
        field.smartInsertDeleteType = .no
        field.inlinePredictionType = .no
        if #available(iOS 18, *) {
            field.mathExpressionCompletionType = .no
        }
        field.addTarget(context.coordinator, action: #selector(Coordinator.editingChanged(_:)), for: .editingChanged)
        return field
    }

    func updateUIView(_ field: UITextField, context: Context) {
        context.coordinator.text = $text
        if field.text != text { field.text = text }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(text: $text)
    }

    @MainActor
    final class Coordinator: NSObject {
        var text: Binding<String>

        init(text: Binding<String>) {
            self.text = text
        }

        @objc func editingChanged(_ field: UITextField) {
            text.wrappedValue = field.text ?? ""
        }
    }
}
#endif
