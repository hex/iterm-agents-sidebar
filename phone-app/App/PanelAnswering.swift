// ABOUTME: The list and the tray answer the same question, one step at a time, with different row layouts.
import PhonePairing
import SwiftUI

private enum PanelCardSettled: EnvironmentKey {
    static let defaultValue: @MainActor @Sendable () -> Bool = { false }
}

private enum PanelButtonsHidden: EnvironmentKey {
    static let defaultValue = false
}

extension EnvironmentValues {
    /// A card drawn as a picture of itself: its answers and commands take no tap, so VoiceOver passes them by.
    var panelButtonsHidden: Bool {
        get { self[PanelButtonsHidden.self] }
        set { self[PanelButtonsHidden.self] = newValue }
    }

    /// The lead's position guards every answer drawn on its card, including a teammate's.
    var panelCardSettled: @MainActor @Sendable () -> Bool {
        get { self[PanelCardSettled.self] }
        set { self[PanelCardSettled.self] = newValue }
    }
}

/// What this phone answered on a card, so the rows it spent stay spent until the card asks something else.
struct PanelAnswerMark: Equatable {
    /// The gate's id, or the question's text (a set's first).
    let question: String
    /// How many steps of a set were answered here.
    var steps: Int
    /// The row last answered: an option's number, "yes", "no", "ticks" or "submit".
    var picked: String
}

/// The mark belongs to the gate id or the first question of a set, never to the session's previous question.
struct PanelAnswering {
    let mark: PanelAnswerMark?
    let asked: PanelAsked?

    init(_ row: PanelRow, sent: PanelAnswerMark?) {
        let first: String? = switch row.question {
        case let .gate(_, _, id, _): id
        case let .choice(text, _, _, _, _, _, _): text
        case nil: nil
        }
        mark = sent?.question == first ? sent : nil
        asked = PanelAsked.of(row, steps: mark?.steps ?? 0)
    }

    /// The step's own question inside a set, the set's last step's call to submit, or the question as the Mac names it.
    func words(_ text: String?, _ set: [PanelSetQuestion]) -> String? {
        if case .submit = asked { return "Ready to submit your answers?" }
        let step = mark?.steps ?? 0
        return set.indices.contains(step) ? set[step].question : text
    }

    /// The few words the agent names that question by.
    func heading(_ header: String?, _ set: [PanelSetQuestion]) -> String? {
        if case .submit = asked { return nil }
        let step = mark?.steps ?? 0
        let named = set.indices.contains(step) ? set[step].header : header
        return named.flatMap { $0.isEmpty ? nil : $0 }
    }
}

/// The answer rows of a waiting card, one block of rows each 44 pt or more, each led by the key the agent's prompt
/// takes for it: a tap sends it, a spinner shows while it is out, and a check once the Mac took it; the rows a sent
/// answer spent stay spent. An answer that ends the question closes the sheet once the Mac took it.
/// VoiceOver skips the answer and tick buttons in the settings preview.
struct PanelAnswers: View {
    enum Surface { case tray, card }
    let asked: PanelAsked
    let row: PanelRow
    let session: PanelSessionID
    let answer: PanelAnswering
    private var mark: PanelAnswerMark? { answer.mark }
    let ink: PanelInk
    let actions: PanelActions?
    let surface: Surface
    @Environment(\.panelCardSettled) private var cardSettled
    @Environment(\.panelButtonsHidden) private var answersHidden
    @Environment(\.panelTaskmaster) private var taskmaster
    @Environment(\.taskmasterPulse) private var pulse
    @Environment(\.accessibilityReduceMotion) private var still
    /// Closes the sheet once the Mac took an answer that ends the question, whether or not these rows are still
    /// drawn by then; nil in the iPad's column, where the menu stays and the rows give way to it.
    let onQuestionEnded: (() -> Void)?
    private var ticks: Set<Int> { actions?.ticks(for: row.sessionID, asked: asked) ?? [] }

    var body: some View {
        switch surface {
        case .card:
            VStack(spacing: px(4)) { rows }
        case .tray:
            VStack(alignment: .leading, spacing: 12) {
                if let question = row.question { SessionQuestion(question: question, answer: answer, ink: ink) }
                VStack(spacing: 0) { rows }
                    .background(ink.card, in: .rect(cornerRadius: 22))
                if case .shown = asked {
                    Text("Answer this one in its pane on the Mac.").font(.footnote).foregroundStyle(ink.dim)
                }
            }
        }
    }

    private var pending: PanelAnswerMark? { actions?.answering[row.sessionID] }

    /// A set's pick belongs only to its first step. A tap can already have taken the phone to another step.
    private var choice: PanelTaskmaster.Choice? {
        guard surface == .card, taskmaster?.on == true, let choice = pulse?.picks[row.sessionID] ?? taskmaster?.choice,
              choice.session == row.sessionID, choice.question == row.question?.id,
              case let .pick(options, _, step) = asked, step == .lone || step == .question(0),
              choice.pick.number <= options.count else { return nil }
        return choice
    }

    @ViewBuilder private var rows: some View {
        switch asked {
        case let .gate(id, yesKey):
            let spent = mark?.question == id
            answer(key: yesKey, label: "Yes", id: "yes", spent: spent, divided: false) {
                send(.answer(session, gate: .yes, id: id), words: "Yes", mark: PanelAnswerMark(question: id, steps: 1, picked: "yes"))
            }
            answer(key: "esc", label: "No", id: "no", spent: spent, divided: true) {
                send(.answer(session, gate: .no, id: id), words: "No", mark: PanelAnswerMark(question: id, steps: 1, picked: "no"))
            }
        case let .pick(options, first, step):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                answer(key: String(index + 1), label: label, id: String(index + 1), spent: spent, divided: index > 0) {
                    guard let option = PanelOption(index + 1) else { return }
                    send(.answer(session, pick: option, question: first, step: step), words: "\(index + 1) · \(label)",
                         mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: String(index + 1)))
                }
            }
        case let .ticks(options, first, step, next):
            let spent = step == .lone && mark != nil
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                tick(index + 1, label: label, spent: spent, divided: index > 0)
            }
            let picks = PanelTicks(ticks)
            answer(key: nil, label: next ? "Next" : "Submit", id: "ticks", spent: spent, ready: picks != nil,
                   divided: true) {
                guard let picks else { return }
                send(.answer(session, ticks: picks, question: first, step: step),
                     words: picks.numbers.map(String.init).joined(separator: ", "),
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "ticks"))
            }
        case let .submit(first):
            let spent = mark.map { $0.steps > 0 && $0.picked == "submit" } ?? false
            answer(key: "1", label: "Submit answers", id: "submit", spent: spent, divided: false) {
                send(.submit(session, question: first), words: "Submit answers",
                     mark: PanelAnswerMark(question: first, steps: (mark?.steps ?? 0) + 1, picked: "submit"))
            }
        case let .shown(options):
            ForEach(Array(options.enumerated()), id: \.offset) { index, label in
                answerLabel(key: String(index + 1), label: label)
                    .overlay(alignment: .top) { if index > 0 { rule } }
                    .accessibilityElement(children: .ignore)
                    .allowsHitTesting(false)
                    .accessibilityLabel(label)
                    .accessibilityHidden(surface == .card)
            }
        }
    }

    private func send(_ request: PanelRequest<PanelDone>, words: String, mark: PanelAnswerMark) {
        actions?.answer(request, session: row.sessionID, subject: row.label, words: words, mark: mark,
                       taken: asked.closesAfterAnswer ? onQuestionEnded : nil)
    }

    @ViewBuilder private var rule: some View {
        if surface == .tray { Rectangle().fill(ink.rule).frame(height: 1).padding(.leading, 14) }
    }

    /// An option's words, and the "(Recommended)" the agent wrote after them in the dim ink.
    private func words(_ option: PanelOptionWords) -> some View {
        let mark = option.recommended ? Text(verbatim: " (Recommended)").foregroundStyle(ink.dim) : Text(verbatim: "")
        return Text("\(Text(verbatim: option.words).foregroundStyle(ink.fg))\(mark)")
            .font(.body)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder private func answerLabel(key: String?, label: String, tick: Bool? = nil,
                                          out: Bool = false, picked: Bool = false, chosen: Bool = false) -> some View {
        switch surface {
        case .card:
            let solid = chosen && choice?.typed == true
            let ground = solid ? ink.taskmasterPick : chosen ? ink.hoodOn.opacity(0.42) : ink.blockedText.opacity(0.14)
            HStack(alignment: .firstTextBaseline, spacing: px(7)) {
                if let key { Text(key).foregroundStyle(solid ? ink.taskmasterPickInk : chosen ? ink.fg : ink.blockedText) }
                Text(label).foregroundStyle(solid ? ink.taskmasterPickInk : ink.fg).panelLineLimit(1)
                Spacer(minLength: 0)
                if let tick {
                    Image(systemName: tick ? "checkmark.square.fill" : "square").foregroundStyle(ink.blockedText)
                }
                status(out: out, picked: picked)
            }
            .panelFont(11.5, .medium)
            .padding(.horizontal, px(9))
            .frame(minHeight: 44)
            .background(ground, in: .rect(cornerRadius: px(6)))
            .overlay {
                RoundedRectangle(cornerRadius: px(6))
                    .strokeBorder(ink.hoodOn.opacity(chosen && !solid ? 1 : 0), lineWidth: 1.5)
                    .allowsHitTesting(false)
            }
            .animation(still ? nil : .easeOut(duration: 0.16), value: chosen)
            .contentShape(.rect)
        case .tray:
            HStack(spacing: 12) {
                if let tick {
                    Image(systemName: tick ? "checkmark.square.fill" : "square").font(.title3).foregroundStyle(ink.fg)
                        .frame(minWidth: 30)
                } else if let key {
                    PanelKeycap(key: key, ink: ink)
                }
                if key == nil {
                    Text(label).font(.body.weight(.semibold)).foregroundStyle(ink.fg)
                } else {
                    words(PanelOptionWords(label))
                }
                Spacer(minLength: 0)
                status(out: out, picked: picked)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .frame(minHeight: 52)
            .contentShape(.rect)
        }
    }

    @ViewBuilder private func status(out: Bool, picked: Bool) -> some View {
        if out || picked {
            // The spinner while the answer is out gives way to the check in 200 ms once the Mac takes it.
            ZStack {
                if out {
                    ProgressView().transition(.opacity)
                } else {
                    Image(systemName: "checkmark").font(.body.weight(.semibold)).foregroundStyle(ink.sevOk)
                        .transition(.opacity)
                }
            }
            .animation(.easeOut(duration: 0.2), value: out)
            .accessibilityHidden(true)
        }
    }

    /// `ready` false holds a row that has nothing to send yet: Submit with no option ticked.
    private func answer(key: String?, label: String, id: String, spent: Bool, ready: Bool = true, divided: Bool,
                        _ action: @escaping () -> Void) -> some View {
        let picked = spent && mark?.picked == id
        let out = pending?.picked == id
        let chosen = choice.map { String($0.pick.number) == id } ?? false
        let typed = choice?.typed == true
        let seated = chosen && choice == taskmaster?.choice && !still
        let ringing = chosen && pulse?.ringing == true && choice == pulse?.taskmaster.choice
        return Button {
            guard !typed, surface == .tray || cardSettled() else { return }
            action()
        } label: {
            answerLabel(key: key, label: label, out: out, picked: picked, chosen: chosen)
        }
        .buttonStyle(.plain)
        // A disabled plain button dims its label. A typed answer has its own ink, and takes the tap without an action:
        // let through, it would open the card's tray.
        .disabled(!typed && (spent || !ready || pending != nil))
        .opacity(typed ? (chosen ? 1 : 0.5) : (spent || !ready) && !picked ? 0.5 : 1)
        .animation(still ? nil : .easeOut(duration: 0.24), value: typed && !chosen)
        .modifier(TaskmasterSwell(start: ringing ? pulse?.start : nil, green: ink.hoodOn))
        .taskmasterAnswer(seated)
        .overlay(alignment: .top) { if divided { rule } }
        .accessibilityLabel(chosen ? "\(label), the taskmaster's choice" : label)
        .accessibilityValue(out ? "Sending" : picked ? "Sent" : "")
        .accessibilityIdentifier(surface == .card ? "panel.answer" : "tray.answer")
        .accessibilityHidden(answersHidden || typed)
    }

    private func tick(_ number: Int, label: String, spent: Bool, divided: Bool) -> some View {
        let on = ticks.contains(number)
        return Button {
            guard surface == .tray || cardSettled() else { return }
            actions?.toggle(number, for: row.sessionID, asked: asked)
        } label: {
            answerLabel(key: String(number), label: label, tick: on)
        }
        .buttonStyle(.plain)
        .disabled(spent || pending != nil)
        .overlay(alignment: .top) { if divided { rule } }
        .accessibilityLabel(label)
        .accessibilityAddTraits(on ? .isSelected : [])
        .accessibilityIdentifier(surface == .card ? "panel.tick" : "tray.tick")
        .accessibilityHidden(answersHidden)
    }
}

/// The row grows for 45% of the swell and settles for the rest. The ring runs on after it.
private struct TaskmasterSwell: ViewModifier {
    let start: ContinuousClock.Instant?
    let green: Color

    func body(content: Content) -> some View {
        TimelineView(.animation(paused: start == nil)) { _ in
            let elapsed = start?.duration(to: .now) ?? TaskmasterPulse.duration
            let progress = min(1, elapsed / TaskmasterPulse.duration)
            let remaining = (1 - progress) * (1 - progress)
            let spread = CGFloat(10 * (1 - remaining))
            content
                .overlay {
                    if start != nil {
                        RoundedRectangle(cornerRadius: px(6) + spread)
                            .strokeBorder(green.opacity(0.9 * remaining), lineWidth: spread)
                            .padding(-spread)
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
                }
                .scaleEffect(scale(at: elapsed))
        }
    }

    private func scale(at elapsed: Duration) -> CGFloat {
        let time = min(1, elapsed / Duration.milliseconds(360))
        if time < 0.45 {
            let remaining = 1 - time / 0.45
            return 1.035 - 0.035 * CGFloat(remaining * remaining)
        }
        // Slip just under the resting size before settling.
        let t = (1 - time) / 0.55
        return 1 + 0.035 * CGFloat(t * t * (2 * t - 1))
    }
}

/// The key the agent's prompt takes for an answer, drawn as a key: a digit, or esc.
private struct PanelKeycap: View {
    let key: String
    let ink: PanelInk

    var body: some View {
        Text(key).font(.callout.monospacedDigit().weight(.semibold)).foregroundStyle(ink.fg)
            .padding(.horizontal, 6)
            .frame(minWidth: 30, minHeight: 30)
            .background(ink.fg.opacity(0.07), in: .rect(cornerRadius: 7))
            .overlay(alignment: .bottom) {
                // The key's lower edge, as a keycap's.
                RoundedRectangle(cornerRadius: 7).strokeBorder(ink.rule, lineWidth: 1)
            }
            .accessibilityHidden(true)
    }
}
