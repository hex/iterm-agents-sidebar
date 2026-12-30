// ABOUTME: The question being read out, as the list's asking card enlarged to fill a screen: who asks, what, and its choices.
import PhonePairing
import PhoneVoice
import SwiftUI

/// Type for a screen read from a stand: a size of the drawings, which grows with the iOS text size as `style` does.
struct VoiceFont: ViewModifier {
    @ScaledMetric private var size: CGFloat
    private let weight: UIFont.Weight
    private let mono: Bool

    init(_ size: CGFloat, _ weight: UIFont.Weight, as style: Font.TextStyle, mono: Bool) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style)
        self.weight = weight
        self.mono = mono
    }

    func body(content: Content) -> some View {
        content.font(Font(mono ? UIFont.monospacedSystemFont(ofSize: size, weight: weight)
                              : UIFont.systemFont(ofSize: size, weight: weight)))
    }
}

extension UIFont.Weight {
    /// Between semibold and bold, as the list's asking card has a name.
    static let name = UIFont.Weight(0.35)
}

extension View {
    func voiceFont(_ size: CGFloat, _ weight: UIFont.Weight = .regular, as style: Font.TextStyle = .body,
                   mono: Bool = false) -> some View {
        modifier(VoiceFont(size, weight, as: style, mono: mono))
    }
}

struct VoiceCard: View {
    let wait: Wait
    let state: Talk
    let mark: PanelProviderMark?
    let ink: PanelInk
    let tap: (Tap) -> Void
    @ScaledMetric(relativeTo: .title3) private var markSize: CGFloat = 22

    private var screen: PhoneVoice.Screen { state.screen }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if case .choice(let questions) = wait.kind, questions.count > 1 {
                let place = Text("Question \(screen.step + 1) of \(questions.count)").voiceFont(15, as: .subheadline)
                    .foregroundStyle(ink.blockedText)
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 9) { name; Spacer(minLength: 0); place }
                    VStack(alignment: .leading, spacing: 4) { name; place }
                }
            } else {
                name
            }
            Text(verbatim: heading).voiceFont(31, .bold, as: .largeTitle).tracking(-0.6)
                .foregroundStyle(ink.fg)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("voice.question")
            details.fixedSize(horizontal: false, vertical: true)
            if !choices.isEmpty {
                VStack(spacing: 9) { ForEach(choices) { row($0) } }.padding(.top, 18)
            }
        }
        .padding(23)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.blockedBg, in: .rect(cornerRadius: 26))
        .overlay {
            RoundedRectangle(cornerRadius: 26).strokeBorder(ink.blockedBorder, lineWidth: 3).allowsHitTesting(false)
        }
        .accessibilityElement(children: .contain)
    }

    private var name: some View {
        HStack(spacing: 9) {
            if let mark {
                mark.glyph.fill(mark.colour(ink)).frame(width: markSize, height: markSize)
                    .accessibilityElement().accessibilityLabel(mark.spoken)
            }
            Text(verbatim: wait.session).voiceFont(20, .name, as: .title3).tracking(-0.3)
                .foregroundStyle(ink.blockedText)
                .accessibilityIdentifier("voice.session")
        }
    }

    private var heading: String {
        switch wait.kind {
        case .choice(let questions): questions[screen.step].text
        case .screen: "Needs its own screen"
        case .permission(let tool, _, _, _):
            switch Act(tool: tool) {
            case .command: "Run a command?"
            case .change: "Change a file?"
            case .use(let tool): "Use \(tool)?"
            }
        }
    }

    /// The command or the file, the agent's reason, and what the Mac does not have of them: all that the voice says.
    @ViewBuilder private var details: some View {
        if case .permission(_, let reason, let text, _) = wait.kind {
            if !text.isEmpty {
                Text(verbatim: text).voiceFont(18, .medium, mono: true).lineSpacing(3).foregroundStyle(ink.fg).padding(.top, 18)
                    .accessibilityIdentifier("voice.command")
            }
            if let missing = wait.missing {
                Text(verbatim: missing).voiceFont(18, .semibold).lineSpacing(3).foregroundStyle(ink.warn).padding(.top, 12)
                    .accessibilityIdentifier("voice.missing")
            }
            if !reason.isEmpty {
                Text(verbatim: reason).voiceFont(18).lineSpacing(3).foregroundStyle(ink.fg).padding(.top, 12)
            }
        }
    }

    // MARK: The choices

    private struct Choice: Identifiable {
        /// A question's number, from one. A permission's two answers go by their place.
        let id: Int
        let words: String
        let tap: Tap
        var number: String?
        var picked = false
    }

    private var choices: [Choice] {
        switch wait.kind {
        case .screen: return []
        case .permission:
            return [Choice(id: 1, words: "Go ahead", tap: .goAhead, picked: screen.selection == .allow),
                    Choice(id: 2, words: "Decline", tap: .decline, picked: screen.selection == .deny)]
        case .choice(let questions):
            let picks: [Int] = if case .picks(let picks) = screen.selection { picks } else { [] }
            return questions[screen.step].options.enumerated().map { index, words in
                Choice(id: index + 1, words: words, tap: .choice(index + 1), number: String(index + 1),
                       picked: picks.contains(index + 1))
            }
        }
    }

    private var several: Bool {
        if case .choice(let questions) = wait.kind { questions[screen.step].several } else { false }
    }

    private func row(_ choice: Choice) -> some View {
        let notSent = if case .notSent = screen.delivery { true } else { false }
        let solid = choice.picked && !notSent
        let out = notSent || state.skipped || (screen.selection != nil ? !choice.picked : choice.number != nil && !state.asked.contains(choice.id))
        return SwiftUI.Button { tap(choice.tap) } label: {
            HStack(spacing: 13) {
                if let number = choice.number { Text(number).foregroundStyle(solid ? ink.onOrange : ink.blockedText) }
                Text(verbatim: choice.words).foregroundStyle(solid ? ink.onOrange : ink.fg)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                if solid, screen.delivery == .sent {
                    Image(systemName: "checkmark").voiceFont(18, as: .title2).foregroundStyle(ink.onOrange)
                } else if several {
                    Image(systemName: solid ? "checkmark.square.fill" : "square")
                        .foregroundStyle(solid ? ink.onOrange : ink.blockedText)
                }
            }
            .voiceFont(22, .semibold, as: .title2)
            .padding(.horizontal, 16)
            .padding(.vertical, 8)
            .frame(maxWidth: .infinity, minHeight: 66)
            .background(solid ? ink.blockedBorder : ink.blockedText.opacity(0.14), in: .rect(cornerRadius: 14))
            .overlay {
                if state.reading == choice.id {
                    RoundedRectangle(cornerRadius: 14).strokeBorder(ink.blockedBorder, lineWidth: 3)
                }
            }
            .opacity(out ? 0.45 : 1)
            .contentShape(.rect)
        }
        // A row that takes no tap stays enabled, since a disabled button dims its own label. The conversation drops the tap.
        .buttonStyle(.plain)
        .id(choice.id)
        .accessibilityLabel([choice.number, choice.words].compactMap { $0 }.joined(separator: ", "))
        .accessibilityValue(solid && screen.delivery == .sent ? "Sent" : "")
        .accessibilityAddTraits(solid ? .isSelected : [])
        .accessibilityIdentifier("voice.choice")
    }
}
