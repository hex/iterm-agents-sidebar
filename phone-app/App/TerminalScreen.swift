// ABOUTME: The terminal view: a glass Done and the card's state over the pane fitted to the phone, then a glass bar of
// ABOUTME: keys and the composer above the keyboard, with a camera for a photo and its line, and why the terminal ended
// ABOUTME: with Open again; leaving it or the foreground closes it.
import PhonePairing
import SwiftUI

/// The card a terminal's camera sends a photo to: the toasts are drawn on the panel beneath the terminal, so the
/// terminal follows its photo's toast in a line of its own.
struct TerminalPhoto {
    let pane: PanelPane
    let session: PanelSessionID
    let subject: String
    let actions: PanelActions
}

struct TerminalScreen: View {
    let visit: TerminalVisit
    let ink: PanelInk
    /// Only a visit from the tray shows a card's state and offers a camera.
    let trayTime: Double?
    let done: () -> Void
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var photoAsked = false
    @State private var photoTarget: TerminalPhoto?
    @ScaledMetric(relativeTo: .body) private var keySide: CGFloat = 44
    @ScaledMetric(relativeTo: .body) private var sendSide: CGFloat = 36

    private var session: TerminalSession { visit.session }
    private var frame: PanelFrame { visit.actions.terminalFrame }
    private var current: (row: PanelRow, agent: Bool)? {
        for group in frame.groups {
            if let row = group.rows.first(where: { $0.tmuxPane == session.pane }) {
                return (row, group.name == "AGENTS")
            }
        }
        return nil
    }

    private var face: CardFace? {
        guard let now = trayTime, let current, current.agent else { return nil }
        let row = current.row
        if row.depth > 0 { return CardFace(row, now: now) }
        // Only the lead's chip needs the tray's grouping, including unreadable teammates.
        return PanelBuckets(frame, now: now).card(row.sessionID)?.face(now: now)
    }

    private var photo: TerminalPhoto? {
        guard trayTime != nil, let current, current.agent, current.row.takesPhoto,
              let id = PanelSessionID(current.row.sessionID) else { return nil }
        return TerminalPhoto(pane: session.pane, session: id, subject: current.row.label, actions: visit.actions)
    }

    var body: some View {
        ZStack {
            TerminalPane(session: session, ink: ink).id(session.id)
        }
        .padding(.horizontal, 12)
        .safeAreaInset(edge: .top, spacing: 0) { topBar }
        .safeAreaInset(edge: .bottom, spacing: 0) { controls }
        .background(ink.bg.ignoresSafeArea())
        .onAppear { visit.appear() }
        // The library can still be loading this choice when another pane opens its own photo menu.
        .modifier(PhotoPicking(asking: $photoAsked) { [target = photoTarget] picked, size, words in
            guard let target else { return }
            let id = target.actions.sendPhoto(picked, size: size, words: words,
                                              session: target.session, subject: target.subject)
            visit.photoToast = (target.pane, id)
        })
        .onDisappear { visit.leave(foregroundLost: false) }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { visit.leave(foregroundLost: true) }
        }
    }

    private var open: Bool { session.phase == .open }

    // MARK: Top bar

    /// Done in a glass capsule, the card's name centred, and its state: the two sides take equal shares of the room
    /// the name leaves, so the name stays centred. At an accessibility size the name takes a line of its own under them.
    private var topBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Button(action: done) {
                    Text("Done").font(.headline).foregroundStyle(ink.fg)
                        .padding(.horizontal, 16)
                        .frame(minHeight: 44)
                        .contentShape(.capsule)
                }
                .buttonStyle(.plain)
                .glass(in: .capsule)
                .fixedSize()
                .accessibilityIdentifier("terminal.done")
                .frame(maxWidth: .infinity, alignment: .leading)
                if !typeSize.isAccessibilitySize { title.layoutPriority(1) }
                Group {
                    if let face { TerminalStateChip(face: face, ink: ink) }
                }
                .frame(maxWidth: .infinity, alignment: .trailing)
            }
            if typeSize.isAccessibilitySize { title }
        }
        .padding(.horizontal, 16)
        .padding(.top, 4)
        .padding(.bottom, 8)
    }

    private var title: some View {
        Text(current?.row.label ?? session.label)
            .font(.headline)
            .foregroundStyle(ink.fg)
            .lineLimit(1)
            .accessibilityAddTraits(.isHeader)
            .accessibilityIdentifier("terminal.title")
    }

    // MARK: Controls

    /// The lines that say how the terminal stands, the keys and the composer, on one glass bar.
    private var controls: some View {
        VStack(alignment: .leading, spacing: 8) {
            switch session.phase {
            case .opening:
                HStack(spacing: 8) {
                    ProgressView().tint(ink.fg)
                    Text("Opening the terminal…").font(.footnote).foregroundStyle(ink.dim)
                }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("terminal.opening")
            case .open:
                EmptyView()
            case let .ended(end):
                ended(end)
            }
            if let photo = visit.photoToast, let toast = visit.actions.toasts.first(where: { $0.id == photo.id }) {
                Text(photo.pane == session.pane ? toast.words : "\(toast.subject): \(toast.words)")
                    .font(.footnote)
                    .foregroundStyle(ink.fg)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("terminal.photo")
            }
            keyBar
            composer
        }
        .padding(10)
        .glass(in: .rect(cornerRadius: 34), interactive: false)
        .padding(.horizontal, 8)
        .padding(.bottom, 4)
    }

    private func ended(_ end: TerminalEnd) -> some View {
        HStack(alignment: .center, spacing: 12) {
            Text(end.words)
                .font(.footnote)
                .foregroundStyle(ink.fg)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("terminal.end")
            Button("Open again") { visit.open() }
                .font(.body.weight(.semibold))
                .foregroundStyle(ink.accentInk)
                .padding(.horizontal, 14)
                .frame(minHeight: max(44, keySide))
                .background(Color.panelOrange, in: .rect(cornerRadius: 12))
                .buttonStyle(.plain)
                .accessibilityIdentifier("terminal.openAgain")
        }
    }

    // MARK: Key bar

    private struct KeyFace {
        /// Next moves the visit without sending a key to tmux.
        let key: TerminalKey?
        let title: String?
        let symbol: String?
        let spoken: String
        /// A key named in words, which reads in the system font; the keys' own names read in mono.
        var worded = false
    }

    /// Esc, ^C, Tab, Shift-Tab and next, then the arrows and Enter.
    private static let rows = [
        [
            KeyFace(key: .escape, title: "esc", symbol: nil, spoken: "Escape"),
            KeyFace(key: .controlC, title: "^C", symbol: nil, spoken: "Control C"),
            KeyFace(key: .tab, title: "tab", symbol: nil, spoken: "Tab"),
            KeyFace(key: .shiftTab, title: "⇧tab", symbol: nil, spoken: "Shift Tab"),
            KeyFace(key: nil, title: "next", symbol: nil, spoken: "Next terminal", worded: true),
        ],
        [
            KeyFace(key: .left, title: nil, symbol: "arrow.left", spoken: "Left arrow"),
            KeyFace(key: .up, title: nil, symbol: "arrow.up", spoken: "Up arrow"),
            KeyFace(key: .down, title: nil, symbol: "arrow.down", spoken: "Down arrow"),
            KeyFace(key: .right, title: nil, symbol: "arrow.right", spoken: "Right arrow"),
            KeyFace(key: .enter, title: "return", symbol: nil, spoken: "Enter", worded: true),
        ],
    ]

    /// Each key is 44 pt or more. Next can leave an opening or ended pane. A row whose keys are wider than
    /// the screen, as at the largest text sizes, scrolls sideways.
    private var keyBar: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Self.rows.indices, id: \.self) { index in
                ViewThatFits(in: .horizontal) {
                    keyRow(Self.rows[index])
                    ScrollView(.horizontal, showsIndicators: false) { keyRow(Self.rows[index]) }
                }
            }
        }
    }

    private func keyRow(_ faces: [KeyFace]) -> some View {
        KeyRow {
            ForEach(faces, id: \.spoken) { face in
                let enabled = face.key == nil ? visit.canStep : open
                Button {
                    if let key = face.key {
                        session.press(key)
                    } else if let title = visit.step() {
                        AccessibilityNotification.Announcement(title).post()
                    }
                } label: {
                    Group {
                        if let symbol = face.symbol {
                            Image(systemName: symbol).font(.subheadline.weight(.semibold))
                        } else if let title = face.title {
                            Text(title)
                                .font(face.worded ? .subheadline.weight(.semibold)
                                    : .subheadline.weight(.semibold).monospaced())
                                .lineLimit(1)
                                .fixedSize()
                        }
                    }
                    .foregroundStyle(enabled ? ink.fg : ink.dim)
                    .padding(.horizontal, 10)
                    .frame(minWidth: max(44, keySide), maxWidth: .infinity, minHeight: max(44, keySide))
                    .background(ink.fg.opacity(0.07), in: .rect(cornerRadius: 12))
                    // The key's edge, as a keycap's.
                    .overlay { RoundedRectangle(cornerRadius: 12).strokeBorder(ink.rule, lineWidth: 1) }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .disabled(!enabled)
                .accessibilityLabel(face.spoken)
                .accessibilityIdentifier("terminal.key." + (face.key.map { String(describing: $0) } ?? "next"))
            }
        }
    }

    // MARK: Composer

    /// A text field where autocorrect and dictation work; Send types its whole text into the pane at once, then Enter.
    /// Send is grey and off until there is text and the terminal is open; while it is not open the text stays.
    private var composer: some View {
        let pane = session.pane.id
        let text = Binding(get: { visit.drafts[pane] ?? "" }, set: { visit.drafts[pane] = $0 })
        let sendable = open && !text.wrappedValue.isEmpty
        return HStack(alignment: .bottom, spacing: 8) {
            if let photo {
                Button {
                    photoTarget = photo
                    photoAsked = true
                } label: {
                    Image(systemName: "camera").font(.body.weight(.semibold)).foregroundStyle(ink.fg)
                        .frame(width: max(44, keySide), height: max(44, keySide))
                        .background(ink.card, in: .circle)
                        .contentShape(.circle)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Send photo")
                .accessibilityIdentifier("terminal.photoButton")
            }
            HStack(alignment: .bottom, spacing: 8) {
                TextField("Type into the pane", text: text, axis: .vertical)
                    .id(pane)
                    .lineLimit(1...4)
                    .textInputAutocapitalization(.never)
                    .foregroundStyle(ink.fg)
                    .accessibilityIdentifier("terminal.composer")
                    .padding(.vertical, 12)
                    .frame(minHeight: max(44, keySide))
                Button {
                    guard session.pane.id == pane, open else { return }
                    if session.send(text.wrappedValue) { text.wrappedValue = "" }
                } label: {
                    Image(systemName: "arrow.up").font(.body.weight(.bold))
                        .foregroundStyle(sendable ? ink.accentInk : ink.dim)
                        .frame(width: sendSide, height: sendSide)
                        .background(sendable ? Color.panelOrange : ink.fg.opacity(0.1), in: .circle)
                        // The circle is drawn smaller than the tap it takes.
                        .frame(width: max(44, sendSide), height: max(44, sendSide))
                        .contentShape(.circle)
                }
                .buttonStyle(.plain)
                .disabled(!sendable)
                .accessibilityLabel("Send")
                .accessibilityIdentifier("terminal.send")
            }
            .padding(.leading, 16)
            .padding(.trailing, 2)
            .padding(.vertical, 2)
            .background(ink.card, in: .rect(cornerRadius: 24))
        }
    }
}

/// The card's state at the top bar's right: a dot in the state's ink and its word in the text's ink, on a tint of the
/// dot, so the one orange stays on a waiting card's dot.
private struct TerminalStateChip: View {
    let face: CardFace
    let ink: PanelInk

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(dot).frame(width: 6, height: 6)
            Text(face.word).font(.subheadline.weight(.semibold)).foregroundStyle(ink.fg).lineLimit(1)
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 32)
        .background(dot.opacity(0.16), in: .capsule)
        .fixedSize()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(face.word)
        .accessibilityIdentifier("terminal.state")
    }

    private var dot: Color {
        switch face {
        case .waiting: .panelOrange
        case .working: ink.lit
        case .long: ink.warn
        case .done: ink.sevOk
        case .idle, .exited, .noReport: ink.dim
        }
    }
}

/// One row of the key bar: each key at its own width plus an equal share of the room left over, so a wide key such as
/// return is whole and the row still spans the screen. An HStack of keys that fill would cut every key to the
/// same width.
private struct KeyRow: Layout {
    private let spacing: CGFloat = 6

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        let own = ownWidth(sizes)
        return CGSize(width: max(own, proposal.width ?? own), height: sizes.map(\.height).max() ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
        let share = max(0, bounds.width - ownWidth(sizes)) / CGFloat(max(subviews.count, 1))
        var x = bounds.minX
        for (subview, size) in zip(subviews, sizes) {
            let width = size.width + share
            subview.place(at: CGPoint(x: x, y: bounds.minY),
                          proposal: ProposedViewSize(width: width, height: bounds.height))
            x += width + spacing
        }
    }

    /// The keys at their own widths with the gaps between them.
    private func ownWidth(_ sizes: [CGSize]) -> CGFloat {
        sizes.map(\.width).reduce(0, +) + spacing * CGFloat(max(sizes.count - 1, 0))
    }
}
