// ABOUTME: The spoken conversation on the iPhone: one waiting question on a full screen, the voice's state under it, and at
// ABOUTME: most two buttons. A tap may stand in for every word.
import PhonePairing
import PhoneVoice
import SwiftUI

/// PhoneVoice has a Button of its own, the ones a conversation knows.
private typealias Button = SwiftUI.Button

/// Hangs the conversation over the panel, from the iOS that can hear one.
struct VoiceCover: ViewModifier {
    @Binding var isPresented: Bool
    /// The mark of the agent in the session of that name.
    let mark: (String) -> PanelProviderMark?
    /// The owner is there: an answer was understood, which holds the inactivity lock off as a touch does.
    let onUnderstood: () -> Void

    func body(content: Content) -> some View {
        if #available(iOS 26.4, *) {
            content.fullScreenCover(isPresented: $isPresented) {
                VoiceScreen(mark: mark, onUnderstood: onUnderstood) { isPresented = false }
            }
        } else {
            content
        }
    }
}

/// Opens the conversation from the head of what waits: 30 pt to the eye and 44 to the finger, in a line of 32.
struct VoiceButton: View {
    let ink: PanelInk
    let action: () -> Void
    @Environment(\.panelScale) private var scale

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: "mic.fill").panelFont(13).accessibilityHidden(true)
                Text("Answer by voice").panelFont(13)
            }
            .foregroundStyle(ink.onOrange)
            .padding(.leading, 10)
            .padding(.trailing, 13)
            .frame(minHeight: 30 * scale)
            .background(ink.blockedBorder, in: .capsule)
            .frame(minHeight: 44)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .padding(.vertical, -6)
        .accessibilityIdentifier("panel.voice")
    }
}

@available(iOS 26.4, *)
struct VoiceScreen: View {
    let mark: (String) -> PanelProviderMark?
    let onUnderstood: () -> Void
    let onClose: () -> Void
    @State private var talk: VoiceTalk?
    /// How much of the card shows at once.
    @State private var room: CGFloat = 0
    /// Since when the question stands, and since when the buttons of its moment do.
    @State private var stood = (card: ContinuousClock.now, buttons: ContinuousClock.now)
    @Environment(\.colorScheme) private var scheme
    @Environment(\.scenePhase) private var phase
    @Environment(\.verticalSizeClass) private var height
    @Environment(\.accessibilityReduceMotion) private var still

    private var ink: PanelInk { PanelInk(palette: .fixed(dark: scheme == .dark)) }

    var body: some View {
        VStack(spacing: 0) {
            top
            if let talk {
                if let page = Page(talk.state) {
                    pageBody(page, talk.state.screen.answers)
                    VoiceControls(controls: page.offersRetry ? [retry] : [], ink: ink)
                } else {
                    let beside = height == .compact
                    let layout = beside ? AnyLayout(HStackLayout(spacing: 16)) : AnyLayout(VStackLayout(spacing: 0))
                    layout {
                        card(talk)
                        VStack(spacing: 16) {
                            if beside { Spacer(minLength: 0) }
                            VoiceStatus(state: talk.state, level: { talk.sound.level }, ink: ink)
                            #if targetEnvironment(simulator)
                            if let typed = talk.sound as? TypedSound { TypedAnswer(sound: typed) }
                            #endif
                            VoiceControls(controls: controls(talk), ink: ink)
                        }
                    }
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
        .frame(maxWidth: height == .compact ? .infinity : 560, maxHeight: .infinity, alignment: .top)
        .frame(maxWidth: .infinity)
        .background(ink.bg)
        .onAppear { if talk == nil { begin() } }
        // The inactivity lock takes the panel away while the app stays in front.
        .onDisappear { talk?.end(.screenClosed) }
        .onChange(of: phase) { _, phase in if phase == .background { talk?.end(.appGone) } }
        .onChange(of: stand) { old, new in
            stood.buttons = .now
            if old.position != new.position || old.step != new.step { stood.card = .now }
        }
        .onChange(of: talk?.state.understood) { _, count in if let count, count > 0 { onUnderstood() } }
        .task(id: talk?.state.closesAfter) {
            guard let stands = talk?.state.closesAfter else { return }
            do { try await Task.sleep(for: stands) } catch { return }
            onClose()
        }
        .accessibilityAction(.escape, close)
    }

    /// The microphone goes with the tap. The screen is gone only once it has slid away.
    private func close() {
        talk?.end(.screenClosed)
        onClose()
    }

    /// What a tap answers.
    private struct Stand: Equatable {
        var position = 0
        var step = 0
        var confirms = false
        var delivered = false
    }

    private var stand: Stand {
        guard let screen = talk?.state.screen else { return Stand() }
        return Stand(position: screen.position, step: screen.step, confirms: screen.selection != nil, delivered: screen.delivery != nil)
    }

    /// A tap right after a change was meant for what stood there before: a second tap on Skip would pass over a question unheard.
    private func settled(since: ContinuousClock.Instant, _ act: () -> Void) {
        if since.duration(to: .now) >= .milliseconds(700) { act() }
    }

    private func begin() {
        talk?.end(.screenClosed)
        let next = VoiceTalk.onThisDevice()
        talk = next
        next.begin()
    }

    // MARK: The parts

    private var top: some View {
        ZStack {
            HStack {
                Button(action: close) {
                    Image(systemName: "xmark").font(.system(size: 17)).foregroundStyle(ink.fg)
                        .frame(width: 50, height: 50).contentShape(.circle)
                }
                .buttonStyle(.plain)
                .glass(in: .circle)
                .accessibilityLabel("Close")
                .accessibilityIdentifier("voice.close")
                Spacer()
            }
            if let state = talk?.state, state.screen.wait != nil, Page(state) == nil {
                let screen = state.screen
                Text("\(screen.position) of \(screen.total)")
                    .voiceFont(17, .medium).foregroundStyle(ink.dim)
                    .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                    .accessibilityIdentifier("voice.count")
            }
        }
        .frame(height: 50)
    }

    @ViewBuilder private func card(_ talk: VoiceTalk) -> some View {
        let state = talk.state
        if let wait = state.screen.wait {
            ScrollViewReader { list in
                ScrollView {
                    VoiceCard(wait: wait, state: state, mark: mark(wait.session), ink: ink,
                              tap: { tap in settled(since: stood.card) { talk.tap(tap) } })
                        .padding(.vertical, 16)
                }
                .scrollBounceBehavior(.basedOnSize)
                .mask { fadingEnds }
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { room = $0 }
                // The choice being read or picked can be past the edge of a long card, whose room shrinks as words come up.
                .onChange(of: Aim(choice: state.reading ?? picked(state), room: room), initial: true) { _, aim in
                    guard let choice = aim.choice, aim.room > 0 else { return }
                    withAnimation(still ? nil : .easeInOut(duration: 0.25)) { list.scrollTo(choice) }
                }
            }
            // The next question begins at its top.
            .id([state.screen.position, state.screen.step])
        } else {
            Spacer(minLength: 0)
        }
    }

    private struct Aim: Equatable {
        let choice: Int?
        let room: CGFloat
    }

    private func picked(_ state: Talk) -> Int? {
        switch state.screen.selection {
        case .picks(let picks): picks.last
        case .allow: 1
        case .deny: 2
        case nil: nil
        }
    }

    /// Clears the margins the card scrolls into, so a long one fades instead of being cut.
    private var fadingEnds: some View {
        VStack(spacing: 0) {
            LinearGradient(colors: [.clear, .black], startPoint: .top, endPoint: .bottom).frame(height: 16)
            Color.black
            LinearGradient(colors: [.black, .clear], startPoint: .top, endPoint: .bottom).frame(height: 16)
        }
    }

    private func controls(_ talk: VoiceTalk) -> [VoiceControls.Control] {
        let screen = talk.state.screen
        let skip = VoiceControls.Control(id: 1, title: "Skip", symbol: "forward.end.fill", name: "skip") {
            settled(since: stood.buttons) { talk.press(.skip) }
        }
        switch screen.moment {
        case .speaking, .listening:
            if screen.delivery != nil || talk.state.skipped || screen.wait?.kind == .screen { return [skip] }
            if screen.selection != nil {
                return [.init(id: 2, title: "No", name: "no") { settled(since: stood.buttons) { talk.tap(.no) } },
                        .init(id: 3, title: "Yes, send it", name: "yes", prominent: true) {
                            settled(since: stood.buttons) { talk.tap(.yes) }
                        }]
            }
            return [screen.moment == .speaking
                        ? .init(id: 0, title: "Answer now", symbol: "mic.fill", name: "answerNow") {
                            settled(since: stood.buttons) { talk.press(.answerNow) }
                        }
                        : .init(id: 0, title: "Repeat", symbol: "arrow.counterclockwise", name: "repeat") { talk.press(.repeat) },
                    skip]
        case .ready, .asking, .sending, .ended: return []
        }
    }

    private var retry: VoiceControls.Control { .init(id: 0, title: "Try again", name: "tryAgain", action: begin) }

    // MARK: Without a question

    /// What stands in the middle of the screen when no question does.
    private struct Page {
        let title: String
        let detail: String
        var offersRetry = false

        init?(_ state: Talk) {
            if let failure = state.failure {
                (title, detail, offersRetry) = ("The sound failed", failure, true)
                return
            }
            switch state.screen.notice {
            case nil: return nil
            case .nobody: (title, detail) = ("Nobody waits", "This closes by itself.")
            case .unreachable: (title, detail, offersRetry) = ("I can’t reach your Mac", "It has to be awake and online.", true)
            case .notSetUp:
                (title, detail) = ("Voice isn’t set up", "Turn Answer by voice off and on again in Settings.")
            }
        }
    }

    private func pageBody(_ page: Page, _ answers: [SentAnswer]) -> some View {
        GeometryReader { room in
            ScrollView {
                VStack(spacing: 10) {
                    Text(page.title).voiceFont(34, .bold, as: .largeTitle).tracking(-0.7).foregroundStyle(ink.fg)
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("voice.title")
                    Text(verbatim: page.detail).voiceFont(17).foregroundStyle(ink.dim)
                        .accessibilityIdentifier("voice.detail")
                    if !answers.isEmpty { sent(answers).padding(.top, 18) }
                }
                .multilineTextAlignment(.center)
                .padding(.horizontal, 16)
                .frame(maxWidth: .infinity, minHeight: room.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
    }

    private func sent(_ answers: [SentAnswer]) -> some View {
        VStack(spacing: 0) {
            ForEach(Array(answers.enumerated()), id: \.offset) { index, answer in
                HStack(spacing: 10) {
                    Text(verbatim: answer.session).fontWeight(.semibold).foregroundStyle(ink.fg)
                    Text(verbatim: answer.words.joined(separator: ", ")).foregroundStyle(ink.dim)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "checkmark").foregroundStyle(ink.sevOk).accessibilityLabel("Sent")
                }
                .voiceFont(16, as: .callout)
                .multilineTextAlignment(.leading)
                .padding(.horizontal, 16)
                .padding(.vertical, 14)
                .overlay(alignment: .top) { if index > 0 { Rectangle().fill(ink.rule).frame(height: 1) } }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("voice.answer")
            }
        }
        .background(ink.card, in: .rect(cornerRadius: 22))
    }
}

/// The level bars, whose turn it is, and the words heard or said.
private struct VoiceStatus: View {
    let state: Talk
    let level: () -> Float
    let ink: PanelInk

    private var screen: PhoneVoice.Screen { state.screen }

    var body: some View {
        VStack(spacing: 12) {
            VoiceBars(motion: motion, level: level).foregroundStyle(motion == .listening ? ink.blockedBorder : ink.dim)
            Text(turn).voiceFont(17, .semibold).foregroundStyle(ink.dim).accessibilityIdentifier("voice.turn")
            if let words {
                Text(verbatim: words.text).voiceFont(25, .name, as: .title2).tracking(-0.4)
                    .foregroundStyle(words.heard ? ink.dim : ink.fg)
                    .multilineTextAlignment(.center)
                    .lineLimit(3)
                    .minimumScaleFactor(0.6)
                    // The line keeps its room, so the card does not jump for the moment the Mac takes.
                    .opacity(waitsForMac ? 0 : 1)
                    .accessibilityIdentifier("voice.words")
            }
        }
        .frame(maxWidth: .infinity)
    }

    private var motion: VoiceBars.Motion {
        switch screen.moment {
        case .listening: .listening
        case .speaking where screen.delivery == nil && !state.skipped: .speaking
        default: .quiet
        }
    }

    private var turn: String {
        switch screen.moment {
        case .ready, .asking: "Connecting"
        case .speaking: "Speaking"
        case .listening: "Listening"
        case .sending: "Sending"
        case .ended: "Ended"
        }
    }

    /// How an answer ended stays to be read until the next question comes.
    private var waitsForMac: Bool {
        (screen.moment == .sending || screen.moment == .asking) && screen.delivery == nil && !state.skipped
    }

    private var words: (text: String, heard: Bool)? {
        if screen.delivery != nil || state.skipped { return state.line.map { ($0.text, false) } }
        if screen.moment == .ended { return nil }
        if !state.heard.isEmpty { return (state.heard, true) }
        if screen.selection != nil { return ("Send it?", false) }
        if case .choice(let questions) = screen.wait?.kind, screen.moment != .asking,
           state.asked.count < questions[screen.step].options.count { return ("Which one?", false) }
        return nil
    }
}

/// Seventeen bars, which follow the microphone while it listens and stand still with Reduce Motion.
private struct VoiceBars: View {
    enum Motion { case listening, speaking, quiet }
    /// Each bar's share of the full height, in percent.
    private static let tall: [CGFloat] = [28, 46, 72, 40, 88, 60, 100, 52, 78, 34, 64, 92, 48, 70, 30, 56, 24]
    private static let low: [CGFloat] = [18, 24, 20, 30, 22, 26, 34, 24, 30, 20, 26, 32, 22, 26, 18, 22, 16]

    let motion: Motion
    let level: () -> Float
    @Environment(\.accessibilityReduceMotion) private var still

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: still || motion == .quiet)) { clock in
            let time = clock.date.timeIntervalSinceReferenceDate
            HStack(spacing: 5) {
                ForEach(Self.tall.indices, id: \.self) { index in
                    Capsule().frame(width: 6, height: max(6, 0.54 * share(of: index, at: time)))
                }
            }
            .frame(height: 54)
        }
        .accessibilityHidden(true)
    }

    private func share(of index: Int, at time: Double) -> CGFloat {
        switch motion {
        case .quiet: Self.low[index]
        case _ where still: Self.tall[index]
        // A voice close to the microphone peaks near a tenth of the full scale.
        case .listening: Self.tall[index] * (0.25 + 0.75 * min(1, 1.6 * CGFloat(level()).squareRoot()))
        case .speaking: Self.tall[index] * (0.8 + 0.2 * CGFloat(sin(time * 7 + Double(index) * 0.8)))
        }
    }
}

/// At most two buttons. Answer now and Repeat are one to VoiceOver, which would else read the other over the app's voice as
/// they take turns. No and Yes are never what stood there before: the owner has to hear them.
private struct VoiceControls: View {
    struct Control: Identifiable {
        let id: Int
        let title: String
        var symbol: String?
        let name: String
        var prominent = false
        let action: () -> Void
    }

    let controls: [Control]
    let ink: PanelInk

    var body: some View {
        HStack(spacing: 10) {
            ForEach(controls) { control in
                Button(action: control.action) {
                    HStack(spacing: 8) {
                        if let symbol = control.symbol {
                            Image(systemName: symbol).voiceFont(16, as: .title3).accessibilityHidden(true)
                        }
                        Text(control.title).lineLimit(1).minimumScaleFactor(0.7)
                    }
                    .voiceFont(19, control.prominent ? .semibold : .medium, as: .title3)
                    .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                    .foregroundStyle(control.prominent ? ink.onOrange : ink.fg)
                    .padding(.horizontal, 12)
                    .frame(maxWidth: .infinity, minHeight: 58)
                    .contentShape(.capsule)
                }
                .buttonStyle(.plain)
                .modifier(VoiceControlGround(prominent: control.prominent, ink: ink))
                .accessibilityIdentifier("voice.\(control.name)")
            }
        }
        // The card keeps its room while no button stands.
        .frame(minHeight: 58)
    }
}

private struct VoiceControlGround: ViewModifier {
    let prominent: Bool
    let ink: PanelInk

    func body(content: Content) -> some View {
        if prominent { content.background(ink.blockedBorder, in: .capsule) } else { content.glass(in: .capsule) }
    }
}
