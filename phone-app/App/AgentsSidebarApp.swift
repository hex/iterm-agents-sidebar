// ABOUTME: Presents the scan, pairing number and outcome, the lock, and the live panel in the iOS app.
import PhonePairing
import SwiftUI
import UIKit

@main
struct AgentsSidebarApp: App {
    @UIApplicationDelegateAdaptor(NoticeDelegate.self) private var delegate
    @Environment(\.scenePhase) private var scenePhase
    @State private var flow: PairingFlow
    private let panelNow: Double?
    private let panelPick: PanelPick?
    private let panelTray: String?
    private let panelSettings: PanelSettings?
    private let panelWeek: PanelTaskmasterWeek?
    private let panelActions: PanelActions?
    private let panelHold: String?
    private let panelVoice: VoiceSwitch.State?
    private let panelTalking: Bool

    init() {
        #if targetEnvironment(simulator)
        if let capture = CaptureRequest.fromLaunch() {
            let flow = PairingFlow(capturing: capture)
            _flow = State(initialValue: flow)
            panelNow = capture.now
            panelPick = capture.pick
            panelTray = capture.tray
            panelSettings = capture.settings
            panelWeek = capture.week
            panelHold = capture.hold
            panelVoice = capture.voiceSwitch
            panelTalking = capture.talking
            let actions = PanelActions(panel: flow.panel, contexts: capture.contexts, activity: capture.activity)
            if let toast = capture.toast {
                let outcome = CaptureRequest.toast(toast)
                actions.show(PanelToast(id: 1, subject: "cache", action: "/compact",
                                        stashTarget: toast == "draft" ? PanelSessionID("s-luna") : nil, outcome: outcome),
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
        panelWeek = nil
        panelActions = nil
        panelHold = nil
        panelVoice = nil
        panelTalking = false
    }

    var body: some Scene {
        WindowGroup {
            screen
                #if DEBUG && targetEnvironment(simulator)
                .overlay(alignment: .topLeading) {
                    if ProcessInfo.processInfo.arguments.contains("-panelStops") {
                        PanelAccessibilityProbe().frame(width: 1, height: 1)
                    }
                }
                .onChange(of: scenePhase) { _, phase in
                    if phase == .background { ReachProbe.write(as: "app") }
                }
                #endif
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
            PanelScreen(panel: flow.panel, notices: flow.notices, voice: flow.voice, tap: delegate.tap, onScanAgain: flow.scanAgain,
                        onUnderstood: flow.touched, fixedNow: panelNow, initialPick: panelPick, initialTray: panelTray,
                        capturedSettings: panelSettings, capturedWeek: panelWeek, capturedVoice: panelVoice,
                        talking: panelTalking, actions: panelActions)
                .environment(\.panelHeldTile, panelHold)
        case .unlocking:
            LockFrame(snapshot: flow.panel.frame ?? flow.lockFrame) {
                ProgressView("Unlocking mobile access…").frame(maxWidth: .infinity).padding(.vertical, 8)
            }
        case .locked:
            let method = flow.unlockMethod
            LockScreen(snapshot: flow.panel.frame ?? flow.lockFrame, title: "Mobile Access Locked", identifier: "pairing.outcome.locked",
                       detail: "Mobile access locked after five minutes without a touch.",
                       button: method.unlockTitle, symbol: method.symbol, action: flow.unlock)
        case let .unlockAgain(detail):
            let method = flow.unlockMethod
            LockScreen(snapshot: flow.panel.frame ?? flow.lockFrame, title: "Unlock Mobile Access", identifier: "pairing.outcome.unlockAgain",
                       detail: detail, button: method.retryTitle, symbol: method.symbol, action: flow.unlock)
        case let .scan(notice):
            ScanScreen(notice: notice, onCode: flow.scan)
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

/// The Scan, Confirm and Done strip in a glass capsule: a bar over each step's name, filled up to the step it is on.
private struct PairingStepCapsule: View {
    let step: Int

    var body: some View {
        HStack(spacing: 14) {
            ForEach(Array(["Scan", "Confirm", "Done"].enumerated()), id: \.offset) { index, name in
                Text(name)
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(index == step ? .primary : .secondary)
                    .frame(minWidth: 56)
                    .padding(.top, 9)
                    .overlay(alignment: .top) {
                        Capsule().fill(index <= step ? Color(.label) : Color(.tertiarySystemFill)).frame(height: 4)
                    }
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .glass(in: .capsule, interactive: false)
        .frame(maxWidth: .infinity)
        .padding(.top, 8)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Step \(step + 1) of 3")
    }
}

/// The pairing screens' frame after the scan: the step capsule over the step's own content.
private struct PairingSteps<Content: View>: View {
    let step: Int
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            PairingStepCapsule(step: step)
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

/// The lock: one glass slip with the lock, the reason and the one way back in, over an unreadable backdrop.
private struct LockScreen: View {
    let snapshot: PanelFrame?
    let title: String
    let identifier: String
    let detail: String
    let button: String
    let symbol: String
    let action: @MainActor () -> Void
    @ScaledMetric(relativeTo: .subheadline) private var detailSize: CGFloat = 14

    var body: some View {
        LockFrame(snapshot: snapshot) {
            VStack(spacing: 18) {
                HStack(spacing: 14) {
                    Image(systemName: "lock.fill")
                        .font(.system(size: 26))
                        .foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(title)
                            .font(.body.weight(.semibold))
                            .accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier(identifier)
                        Text(detail).font(.system(size: detailSize)).foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                Button(action: action) {
                    Label(button, systemImage: symbol)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity, minHeight: 54)
                        .background(Color.accentColor, in: .capsule)
                        .shadow(color: Color.accentColor.opacity(0.25), radius: 12, y: 8)
                        .contentShape(.capsule)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("pairing.unlock")
            }
        }
    }
}

/// The locked app's frame: the inline title, then a glass slip centred over a blurred backdrop. The system's grey
/// shapes stand in for the list before the first frame arrives.
private struct LockFrame<Slip: View>: View {
    let snapshot: PanelFrame?
    @ViewBuilder let slip: Slip

    var body: some View {
        VStack(spacing: 0) {
            Text("Agents Sidebar").font(.headline).padding(.top, 12).padding(.bottom, 8)
                .accessibilityAddTraits(.isHeader)
            FillingScroll {
                Spacer()
                slip
                    .padding(18)
                    .glass(in: .rect(cornerRadius: 34), interactive: false)
                    .frame(maxWidth: 480)
                    .padding(.horizontal, 16)
                    .frame(maxWidth: .infinity)
                Spacer()
            }
        }
        .background {
            LockBackdrop(snapshot: snapshot)
                .ignoresSafeArea()
                .allowsHitTesting(false)
                .accessibilityHidden(true)
        }
    }
}

/// The list or its grey stand-in, blurred past reading under a pale veil.
private struct LockBackdrop: View {
    let snapshot: PanelFrame?
    @Environment(\.colorScheme) private var scheme
    @PanelTextScale private var textScale

    var body: some View {
        if let snapshot {
            let ink = PanelInk(palette: .fixed(dark: scheme == .dark))
            let now = Date().timeIntervalSince1970
            let context = PanelContext(ink: ink, settings: snapshot.cardSettings ?? .panelDefaults, now: now)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: px(6)) {
                    PanelListRows(frame: snapshot, buckets: PanelBuckets(snapshot, now: now), context: context,
                                  drag: PanelCardDrag())
                }
                .padding(.horizontal, px(8))
                .padding(.top, 110)
            }
            .environment(\.panelScale, textScale)
            .background(ink.bg)
            .compositingGroup()
            .blur(radius: 26 * textScale)
            .overlay(ink.bg.opacity(0.3))
            .clipped()
        } else {
            shapes
        }
    }

    /// Each shape's height, in the list's order from the top.
    private static let cards: [CGFloat] = [64, 150, 96, 120, 72, 96, 64, 64]

    private var shapes: some View {
        ZStack {
            Color(.systemGroupedBackground)
            VStack(alignment: .leading, spacing: 10) {
                ForEach(Array(Self.cards.enumerated()), id: \.offset) { index, height in
                    VStack(alignment: .leading, spacing: 8) {
                        Capsule().fill(Color(.tertiarySystemFill))
                            .frame(width: index.isMultiple(of: 2) ? 120 : 160, height: 10)
                        Capsule().fill(Color(.quaternarySystemFill)).frame(width: 220, height: 8)
                        Spacer(minLength: 0)
                    }
                    .padding(14)
                    .frame(maxWidth: .infinity, minHeight: height, maxHeight: height, alignment: .topLeading)
                    .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 12))
                }
            }
            .padding(.horizontal, 12)
            .padding(.top, 110)
            .frame(maxHeight: .infinity, alignment: .top)
            .blur(radius: 14)
            .scaleEffect(1.08)
            Color(.systemGroupedBackground).opacity(0.5)
        }
        .clipped()
        .accessibilityHidden(true)
    }
}

/// The scan: the camera fills the screen behind a viewfinder cut out of a dimmed feed, with the steps in a glass
/// capsule over it and the instructions on a glass panel at the foot; simulator builds paste the code there instead.
private struct ScanScreen: View {
    let notice: PairingFlow.ScanNotice?
    let onCode: @MainActor @Sendable (String) -> Void
    @State private var cameraError: String?
    #if targetEnvironment(simulator)
    @State private var pastedCode = ""
    #endif

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            QRScanner(onCode: onCode, onError: { cameraError = $0 })
                .ignoresSafeArea()
                .accessibilityHidden(true)
            FillingScroll {
                PairingStepCapsule(step: 0)
                Spacer(minLength: 24)
                viewfinder
                Spacer(minLength: 24)
                panel
            }
            .padding(.horizontal, 8)
            .backgroundPreferenceValue(ViewfinderBounds.self) { bounds in
                // Over the whole screen, so the dim reaches under the bars, with the hole where the viewfinder is.
                GeometryReader { proxy in
                    if let bounds { ViewfinderDim(hole: proxy[bounds]) }
                }
                .ignoresSafeArea()
            }
        }
    }

    /// The square the code is held in: clear, with white corner brackets, and the camera's error inside it.
    private var viewfinder: some View {
        ZStack {
            Color.clear
            if let cameraError {
                Text(cameraError)
                    .foregroundStyle(.white)
                    .multilineTextAlignment(.center)
                    .padding(24)
            }
        }
        .frame(width: 281, height: 281)
        .overlay { ViewfinderCorners().stroke(.white, style: StrokeStyle(lineWidth: 5, lineCap: .round)) }
        .anchorPreference(key: ViewfinderBounds.self, value: .bounds) { $0 }
        .frame(maxWidth: .infinity)
    }

    private var panel: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Pair this device").font(.title2.weight(.bold)).accessibilityAddTraits(.isHeader)
            Text("On your Mac, open Agents Sidebar settings and turn on Mobile access. Its code appears there.")
                .font(.subheadline).foregroundStyle(.secondary).padding(.top, 6)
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
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 24)
        .padding(.top, 22)
        .padding(.bottom, 24)
        .glass(in: .rect(cornerRadius: 34), interactive: false)
        .frame(maxWidth: 520)
        .frame(maxWidth: .infinity)
        .padding(.bottom, 8)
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

/// Where the viewfinder sits, for the dimmed feed around it.
private struct ViewfinderBounds: PreferenceKey {
    static let defaultValue: Anchor<CGRect>? = nil

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = value ?? nextValue()
    }
}

/// The camera's feed dimmed everywhere but the viewfinder, a rounded square cut out of the dim.
private struct ViewfinderDim: View {
    let hole: CGRect

    var body: some View {
        Rectangle()
            .fill(.black.opacity(0.42))
            .overlay {
                RoundedRectangle(cornerRadius: 34)
                    .frame(width: hole.width, height: hole.height)
                    .position(x: hole.midX, y: hole.midY)
                    .blendMode(.destinationOut)
            }
            .compositingGroup()
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

/// The viewfinder's four corner brackets: each a 35 pt arc between arms that reach 60 pt along its sides.
private struct ViewfinderCorners: Shape {
    func path(in rect: CGRect) -> Path {
        let (radius, arm) = (CGFloat(35), CGFloat(60))
        var path = Path()
        let corners = [
            (CGPoint(x: rect.minX, y: rect.minY), CGPoint(x: 1, y: 1)),
            (CGPoint(x: rect.maxX, y: rect.minY), CGPoint(x: -1, y: 1)),
            (CGPoint(x: rect.maxX, y: rect.maxY), CGPoint(x: -1, y: -1)),
            (CGPoint(x: rect.minX, y: rect.maxY), CGPoint(x: 1, y: -1)),
        ]
        for (corner, inward) in corners {
            path.move(to: CGPoint(x: corner.x, y: corner.y + inward.y * arm))
            path.addArc(tangent1End: corner, tangent2End: CGPoint(x: corner.x + inward.x * arm, y: corner.y),
                        radius: radius)
            path.addLine(to: CGPoint(x: corner.x + inward.x * arm, y: corner.y))
        }
        return path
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
