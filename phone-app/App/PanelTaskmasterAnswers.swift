// ABOUTME: What the taskmaster answered in a session since your last prompt there: the line on its card, and in its tray
// ABOUTME: each question with the option taken, how sure the model was and why, and Go back.
import PhonePairing
import SwiftUI

/// The card's line; the answers themselves are in its tray.
struct PanelTaskmasterCardLine: View {
    let words: String
    let ink: PanelInk

    var body: some View {
        HStack(spacing: px(6)) {
            Mark(glyph: PanelMark.taskmaster, size: 12, ink: ink.dim)
            Text(words).panelFont(11).foregroundStyle(ink.dim).panelLineLimit(1)
        }
        .padding(.horizontal, px(10))
        .padding(.bottom, px(8))
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("panel.taskmasterAnswered")
    }
}

/// The answers in the tray. The words are an agent's or a model's, so they are shown as they came.
struct PanelTaskmasterAnswers: View {
    let line: PanelTaskmasterLine
    let ink: PanelInk
    let actions: PanelActions

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                PanelMark.taskmaster.fill(ink.dim).frame(width: 17, height: 17).accessibilityHidden(true)
                Text(line.words).font(.subheadline).foregroundStyle(ink.dim)
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(line.row.taskmasterAnswers) { answer in
                    entry(answer)
                        .overlay(alignment: .top) {
                            if answer.id != line.row.taskmasterAnswers.first?.id { Divider().padding(.leading, 14) }
                        }
                }
            }
            .background(ink.card, in: .rect(cornerRadius: 16))
        }
        .padding(.top, 4)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("tray.taskmaster")
    }

    private func entry(_ answer: PanelTaskmasterAnswer) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(answer.questions.enumerated()), id: \.offset) { index, asked in
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: asked.question).font(.subheadline).foregroundStyle(ink.dim)
                    HStack(alignment: .firstTextBaseline, spacing: 10) {
                        Text(verbatim: panelOptionName(asked.option)).font(.body.weight(.semibold)).foregroundStyle(ink.fg)
                        Spacer(minLength: 0)
                        Text("\(asked.sure)% sure").font(.footnote).foregroundStyle(ink.dim).monospacedDigit().fixedSize()
                    }
                    if let rule = asked.rule {
                        Text(verbatim: panelRuleWords(rule)).font(.footnote).foregroundStyle(ink.dim)
                    }
                }
                .padding(.top, index == 0 ? 0 : 10)
                .accessibilityElement(children: .combine)
            }
            Text(verbatim: answer.reason).font(.footnote).foregroundStyle(ink.dim).padding(.top, 4)
            if let session = PanelSessionID(line.row.sessionID) {
                PanelGoBack(session: session, answer: answer.id, question: answer.questions.first?.question,
                            subject: line.row.label, ink: ink, actions: actions)
                    .padding(.top, 9)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Tells the session you disagree and where its work stood before one answer, and has it ask again.
struct PanelGoBack: View {
    let session: PanelSessionID
    let answer: String
    let question: String?
    let subject: String
    let ink: PanelInk
    let actions: PanelActions
    /// Drawn at the size of the page's own words; it takes a tap across as much as the tray's.
    var small = false

    var body: some View {
        let sent = actions.wentBack.contains(answer), going = actions.goingBack.contains(answer)
        Button { actions.goBack(session, on: answer, subject: subject) } label: {
            Text(sent ? "Asked to go back" : going ? "Going back…" : "Go back")
                .modifier(GoBackFont(small: small)).foregroundStyle(ink.fg)
                .padding(.horizontal, small ? 14 : 18)
                .frame(minHeight: small ? 34 : panelSheetTarget)
                .background(ink.fg.opacity(0.09), in: .capsule)
                .frame(minWidth: panelSheetTarget, minHeight: panelSheetTarget)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(sent || going)
        .opacity(sent || going ? 0.5 : 1)
        .accessibilityHint(question.map { "Has the session ask again: \($0)" } ?? "Has the session ask again")
        .accessibilityIdentifier("taskmaster.goBack")
    }
}

private struct GoBackFont: ViewModifier {
    let small: Bool

    @ViewBuilder func body(content: Content) -> some View {
        if small { content.panelFont(12, .medium) } else { content.font(.subheadline.weight(.medium)) }
    }
}
