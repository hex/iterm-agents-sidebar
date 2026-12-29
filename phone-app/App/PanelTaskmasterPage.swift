// ABOUTME: The taskmaster's page: its hood and switch, how it decides, and what it answered and what it left to you in the
// ABOUTME: last days, read from the Mac every few seconds while the page is open.
import PhonePairing
import SwiftUI

struct PanelTaskmasterPage: View {
    let store: PanelSettingsStore
    let actions: PanelActions
    /// The frame that says which card it decides for now, and names the sessions of the last days.
    let frame: PanelFrame?
    let context: PanelContext
    /// A capture's own answer from the Mac, which the page then does not read.
    let captured: PanelTaskmasterWeek?
    @State private var week: PanelTaskmasterWeek?
    /// Why the last read gave no answer; the page goes on showing what it read before.
    @State private var unread: String?
    /// The decisions open to their reasons, by id.
    @State private var opened: Set<String> = []

    private var ink: PanelInk { context.ink }

    var body: some View {
        PanelSettingsPage(title: PanelSettingsTopic.taskmaster.head, store: store, ink: ink) {} cards: {
            switchCard
            lastDays
        }
        .task {
            if let captured {
                week = captured
                return
            }
            while let read = await actions.taskmasterWeek() {
                switch read {
                case let .answered(answer): (week, unread) = (answer, nil)
                case let .notSent(why), let .noAnswer(why): unread = why
                default: unread = PanelOutcome.of(read, action: "Reading it").text
                }
                do { try await Task.sleep(for: .seconds(5)) } catch { return }
            }
        }
    }

    // MARK: The switch

    private var isOn: Bool { store.isOn(.taskmaster) }

    private var switchCard: some View {
        PanelSettingCard(ink: ink) {
            HStack(spacing: 12) {
                TaskmasterIcon(mood: !isOn ? .off : frame?.taskmaster?.deciding == nil ? .on : .deciding, ink: ink, unit: 34 / 24)
                VStack(alignment: .leading, spacing: 0) {
                    Text(isOn ? "On" : "Off").panelFont(13, .semibold).foregroundStyle(ink.fg)
                    Text(standing).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                PanelSettingSwitch(isOn: isOn, ink: ink)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
            .frame(maxWidth: .infinity, minHeight: 64)
            .panelSwitchRow("Taskmaster", isOn: Binding(get: { isOn }, set: {
                store.save(.toggle(.taskmaster, $0), label: "Taskmaster")
            }), note: standing)
            .accessibilityIdentifier("taskmaster.switch")
            NavigationLink(value: PanelSettingsSheet.Page.howItDecides) {
                PanelSettingPageRow(icon: .symbol("gauge.with.dots.needle.33percent"), name: PanelSettingsTopic.taskmaster.title,
                                    summary: PanelSettingsTopic.taskmasterWay(of: store.values), ink: ink)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(PanelSettingsTopic.taskmaster.title)
            .accessibilityValue(PanelSettingsTopic.taskmasterWay(of: store.values) ?? "")
            .accessibilityIdentifier("taskmaster.howItDecides")
            if let prompt = store.extraPrompt { extraPromptRow(prompt) }
        }
    }

    /// The owner's own words, by their start; a text typed and not saved says so.
    private func extraPromptRow(_ saved: String) -> some View {
        let start = (actions.promptDraft ?? PanelExtraPrompt(saved)).start
        let summary = actions.promptDraft != nil ? "Not saved yet: \(start)"
            : start.isEmpty ? "Your own words, read before every answer" : start
        return NavigationLink(value: PanelSettingsSheet.Page.extraPrompt) {
            PanelSettingPageRow(icon: .symbol("text.quote"), name: "Extra prompt", summary: summary, ink: ink)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Extra prompt")
        .accessibilityValue(summary)
        .accessibilityIdentifier("taskmaster.extraPrompt")
    }

    private var standing: String {
        guard isOn else { return "Every question waits for you" }
        guard case let .wholeNumber(_, wait)? = store.values[PanelWholeNumber.taskmasterWait.rawValue], wait > 0 else {
            return "Picks the recommended option at once, also while you are at the Mac"
        }
        return "Picks the recommended option for a question that has waited \(PanelWords.minutes(wait))"
    }

    // MARK: The last days

    @ViewBuilder private var lastDays: some View {
        if let week {
            HStack(alignment: .firstTextBaseline) {
                Text(week.days == 1 ? "Today" : "Last \(week.days) days").panelFont(12.5, .semibold).foregroundStyle(ink.fg)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                if !week.sessions.isEmpty {
                    Text("\(week.count(.answered)) answered · \(week.count(.left)) left to you")
                        .panelFont(11).foregroundStyle(ink.dim).monospacedDigit()
                }
            }
            .padding(.horizontal, 14)
            .padding(.top, 6)
            .padding(.bottom, -6)
            if week.sessions.isEmpty {
                note("No questions in the last \(week.days) days. What it answers for you, and what it leaves to you, shows here.")
            }
            let names = PanelTaskmasterWeek.folderNames(week.sessions.compactMap(\.folder))
            ForEach(Array(week.sessions.enumerated()), id: \.offset) { _, session in sessionCard(session, names) }
            if week.unread > 0 { note("\(week.unread) \(week.unread == 1 ? "line" : "lines") of its record could not be read.") }
        } else if unread == nil {
            PanelSettingCard(ink: ink) {
                PanelSettingLine(first: true, ink: ink) {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text("Reading what it did…").panelFont(12).foregroundStyle(ink.dim)
                    }
                }
            }
        }
        if let unread {
            Text("The phone could not read what it did\(week == nil ? "" : " since"): \(unread)")
                .panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 14)
                .accessibilityIdentifier("taskmaster.unread")
        }
    }

    private func note(_ words: String) -> some View {
        Text(words).panelFont(11).foregroundStyle(ink.dim).fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 14)
    }

    private func sessionCard(_ session: PanelTaskmasterWeek.Session, _ names: [String: String]) -> some View {
        let live = session.pane.flatMap { pane in
            frame?.groups.lazy.flatMap(\.rows).first { $0.sessionID == pane.text }?.label
        }
        let name = live ?? session.folder.flatMap { names[$0] } ?? "No folder recorded"
        return PanelSettingCard(ink: ink) {
            HStack(alignment: .firstTextBaseline) {
                Text(verbatim: name).panelFont(12.5, .semibold).foregroundStyle(ink.fg)
                Spacer(minLength: 8)
                Text(session.counts).panelFont(11).foregroundStyle(ink.dim).monospacedDigit()
            }
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, minHeight: 40)
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            ForEach(session.decisions, id: \.id) { decision in
                PanelDecision(decision: decision, subject: name, isOpen: opened.contains(decision.id),
                              time: decision.time(now: context.now), ink: ink, actions: actions) {
                    if opened.remove(decision.id) == nil { opened.insert(decision.id) }
                }
                .overlay(alignment: .top) {
                    if decision.id != session.decisions.first?.id {
                        Rectangle().fill(ink.fg.opacity(0.16)).frame(height: 0.5).padding(.leading, 40)
                    }
                }
            }
        }
    }
}

/// One decision as a line, and what it opens to: the other questions asked with it, the option it left with you, the
/// model's reason and, on an answer its session can still take back, Go back. A tick is an answer it gave, the person a
/// question it left to you, the question mark one whose answer it did not see land.
private struct PanelDecision: View {
    let decision: PanelTaskmasterWeek.Decision
    let subject: String
    let isOpen: Bool
    let time: String
    let ink: PanelInk
    let actions: PanelActions
    let toggle: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button(action: toggle) {
                HStack(alignment: .top, spacing: 10) {
                    Mark(glyph: mark.glyph, size: 14, ink: decision.outcome == .answered ? ink.onBadge : ink.dim,
                         spoken: mark.spoken)
                        .frame(width: 16)
                        .padding(.top, 2)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(verbatim: decision.questions.first?.question ?? "The question was not recorded")
                            .panelFont(12).foregroundStyle(ink.fg)
                            .lineLimit(isOpen ? nil : 1)
                        Text(verbatim: decision.outcomeWords).panelFont(11).foregroundStyle(ink.dim)
                            .lineLimit(isOpen ? nil : 2)
                    }
                    .multilineTextAlignment(.leading)
                    Spacer(minLength: 0)
                    Text(time).panelFont(11).foregroundStyle(ink.dim).monospacedDigit().fixedSize().padding(.top, 1)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 9)
                .frame(maxWidth: .infinity, minHeight: panelSheetTarget, alignment: .leading)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)
            .accessibilityValue(isOpen ? "Open" : "Closed")
            .accessibilityIdentifier("taskmaster.decision")
            if isOpen { more.padding(.leading, 40).padding(.trailing, 14).padding(.bottom, 10) }
        }
    }

    private var mark: (glyph: PanelMark.Glyph, spoken: String) {
        switch decision.outcome {
        case .answered: (PanelMark.check, "Answered")
        case .left: (PanelMark.person, "Left to you")
        case .typing: (PanelMark.question, "Not seen to land")
        }
    }

    private var more: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(Array(decision.questions.enumerated()), id: \.offset) { index, asked in
                if index > 0 { Text(verbatim: asked.question).foregroundStyle(ink.fg) }
                if decision.outcome != .answered, let option = asked.option {
                    Text(verbatim: "Recommended: \(panelOptionName(option))" + (asked.sure.map { " · \($0)% sure" } ?? ""))
                        .fontWeight(.medium).foregroundStyle(ink.fg)
                }
                if let rule = asked.rule { Text(verbatim: panelRuleWords(rule)).foregroundStyle(ink.dim) }
                if let reason = asked.reason { Text(verbatim: reason).foregroundStyle(ink.dim) }
            }
            if let pane = decision.pane {
                PanelGoBack(session: pane, answer: decision.id, question: decision.questions.first?.question, subject: subject,
                            ink: ink, actions: actions, small: true)
            }
        }
        .panelFont(11)
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
