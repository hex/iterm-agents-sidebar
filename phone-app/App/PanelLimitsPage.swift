// ABOUTME: Limits: where the account sessions run on stands, in a sentence, then a card per source of limits (each Claude
// ABOUTME: account, then Codex) with its meter rows, its Rename and, held to confirm, the Switch to it.
import PhonePairing
import SwiftUI

/// Limits: where the account sessions run on stands, in a sentence on a card, then a card for every account and for
/// Codex.
struct PanelLimitsPage<Status: View>: View {
    let frame: PanelFrame
    let ink: PanelInk
    let now: Double
    let actions: PanelActions
    @ViewBuilder let status: Status

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: px(16)) {
                VStack(alignment: .leading, spacing: px(6)) { status }
                if let sentence = PanelLimits.sentence(frame, now: now) {
                    words(sentence)
                        .padding(px(12))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(ink.card, in: .rect(cornerRadius: px(8)))
                        .modifier(PanelEdge(kind: .plain, ink: ink))
                }
                sources
            }
            .frame(maxWidth: 600)
            .padding(.horizontal, 16)
            .padding(.top, 8)
            .padding(.bottom, 16)
            .frame(maxWidth: .infinity)
        }
        .background(ink.bg)
        .navigationTitle("Limits")
    }

    private func words(_ sentence: PanelLimitSentence) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(sentence.standing)
                .font(.system(.title3, design: .rounded).weight(.semibold))
                .foregroundStyle(ink.fg)
            if let status = sentence.status {
                Text(status).font(.subheadline).foregroundStyle(ink.warn)
            }
            if let room = sentence.room {
                Text(room)
                    .font(.subheadline)
                    .foregroundStyle(ink.dim)
            }
        }
    }

    private var sources: some View {
        let list = frame.accounts ?? []
        return VStack(alignment: .leading, spacing: px(8)) {
            Text("Accounts")
                .panelFont(11, mono: true)
                .foregroundStyle(ink.dim)
                .padding(.horizontal, px(4))
                .accessibilityAddTraits(.isHeader)
            ForEach(frame.unreadableSections.filter { ["accounts", "codex"].contains($0.name) }, id: \.name) { section in
                Text("\(section.title): the phone can't read them. \(section.refusal.notice)")
                    .panelFont(10, mono: true)
                    .foregroundStyle(ink.dim)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let error = frame.switching?.error {
                Text(verbatim: "accounts hidden: \(error)")
                    .panelFont(10, mono: true)
                    .foregroundStyle(ink.warn)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, px(4))
                    .accessibilityIdentifier("limits.error")
            }
            let auto = list.count > 1 ? frame.cardSettings?.autoSwitch : nil
            if auto != nil || frame.switching?.last != nil || frame.switching?.exhausted.isEmpty == false {
                PanelAccountSwitching(switching: frame.switching, auto: auto, settingsRev: frame.settingsRev, now: now,
                                      ink: ink, actions: actions)
            }
            ForEach(Array(list.enumerated()), id: \.offset) { _, account in
                LimitsSourceCard(source: .account(account, offersSwitch: account.offersSwitch(among: list)), now: now,
                                 ink: ink, actions: actions)
            }
            // A Mac with no stored account shows Claude's windows as its sessions read them.
            let read = PanelLimits.sessionWindows(frame, now: now)
            if !read.isEmpty { LimitsSourceCard(source: .sessions(read), now: now, ink: ink, actions: actions) }
            if frame.accounts != nil {
                PanelAccountsFoot(loginToAdd: frame.loginToAdd, lacksLogin: frame.lacksLogin, actions: actions)
                    .padding(.horizontal, px(4))
            }
            if let codex = frame.codex, !codex.meters.isEmpty {
                LimitsSourceCard(source: .codex(codex), now: now, ink: ink, actions: actions)
            }
        }
    }
}

/// One source of limits on its own card: its head line (provider mark, name, the check on the account sessions run
/// on, and Rename), why its figures are not current, its meter rows, and, under a dotted rule, the held Switch to it.
struct LimitsSourceCard: View {
    enum Source {
        /// A Claude account, and whether its card offers the Switch to it.
        case account(PanelAccount, offersSwitch: Bool)
        case codex(PanelCodex)
        /// Claude's windows as the Mac's sessions read them, with no account stored.
        case sessions([PanelWindow])
    }

    let source: Source
    let now: Double
    let ink: PanelInk
    let actions: PanelActions

    var body: some View {
        VStack(alignment: .leading, spacing: px(2)) {
            switch source {
            case let .account(account, offersSwitch):
                HStack(spacing: px(6)) {
                    AccountLine(name: account.name, codex: false, active: account.active, ink: ink)
                    Spacer(minLength: 0)
                    if let id = account.id { PanelAccountRename(account: account, id: id, actions: actions) }
                }
                .panelLine(22)
                if let status = account.status() {
                    Text(status).panelFont(10, mono: true).foregroundStyle(ink.dim).padding(.bottom, px(2))
                }
                ForEach(Array(account.windows.enumerated()), id: \.offset) { _, window in
                    MeterRow(window: window, now: now, ink: ink, active: account.active)
                }
                if offersSwitch, let id = account.id {
                    PanelAccountSwitch(account: account, id: id, actions: actions, ink: ink)
                        .padding(.horizontal, px(-10))
                        .padding(.top, px(6))
                        .padding(.bottom, px(-8))
                        .overlay(alignment: .top) {
                            PanelDottedRule(ink: ink).padding(.horizontal, px(-10)).padding(.top, px(6))
                        }
                }
            case let .sessions(windows):
                AccountLine(name: "Claude", codex: false, active: false, ink: ink).panelLine(22, alignment: .leading)
                Text("As its sessions last read it").panelFont(10, mono: true).foregroundStyle(ink.dim)
                    .padding(.bottom, px(2))
                ForEach(Array(windows.enumerated()), id: \.offset) { _, window in
                    MeterRow(window: window, now: now, ink: ink)
                }
            case let .codex(codex):
                AccountLine(name: "Codex", codex: true, active: false, ink: ink, model: codex.model).panelLine(22, alignment: .leading)
                ForEach(Array(codex.windows.enumerated()), id: \.offset) { _, window in
                    MeterRow(window: window, now: now, ink: ink)
                }
                // A fallback allowance Codex draws on has its own window and reset: its row says so, so a reserve at
                // 12% is never read as a plan window that has just reset (page.html).
                if let note = codex.reserveNote, let reserve = codex.meters.last {
                    Text(note).panelFont(10, mono: true).foregroundStyle(ink.warn).padding(.top, px(4))
                    MeterRow(window: reserve, now: now, ink: ink, labelInk: ink.warn)
                }
            }
        }
        .padding(.horizontal, px(10))
        .padding(.top, px(7))
        .padding(.bottom, px(8))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(ink.card, in: .rect(cornerRadius: px(8)))
        .modifier(PanelEdge(kind: .plain, ink: ink))
    }
}

/// page.html's dotted rule between the rows of a card: one point of dots and gaps in the faint ink.
struct PanelDottedRule: View {
    let ink: PanelInk

    var body: some View {
        Line()
            .stroke(ink.fg.opacity(0.14), style: StrokeStyle(lineWidth: px(1), dash: [px(1), px(2)]))
            .frame(height: px(1))
            .accessibilityHidden(true)
    }

    private struct Line: Shape {
        func path(in rect: CGRect) -> Path {
            var path = Path()
            path.move(to: CGPoint(x: rect.minX, y: rect.midY))
            path.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
            return path
        }
    }
}
