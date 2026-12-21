// ABOUTME: The terminal view: a glass Done and the card's state over the pane fitted to the phone, then a glass bar of
// ABOUTME: keys and the composer above the keyboard, with a camera for a photo and its line, and why the terminal ended
// ABOUTME: with Open again; leaving it or the foreground closes it.
import PhonePairing
import SwiftUI

/// The card a terminal's camera sends a photo to: the toasts are drawn on the panel beneath the terminal, so the
/// terminal follows its photo's toast in a line of its own.
struct TerminalPhoto {
    let session: PanelSessionID
    let subject: String
    let actions: PanelActions
}

struct TerminalScreen: View {
    let session: TerminalSession
    let ink: PanelInk
    /// The card's state, which the chip at the bar's right says while the terminal is open; nil for a shell's card,
    /// which has none.
    let face: CardFace?
    /// Where the camera's photo goes; nil for a card the Mac types no photo into, which shows no camera.
    let photo: TerminalPhoto?
    let done: () -> Void
    @Environment(\.scenePhase) private var scenePhase
    @State private var text = ""
    @State private var started = false
    @State private var photoAsked = false
    /// The toast of the last photo sent from here, which the photo line says while it stands.
    @State private var photoToast: Int?
    @ScaledMetric(relativeTo: .body) private var keySide: CGFloat = 44
    @ScaledMetric(relativeTo: .body) private var sendSide: CGFloat = 36

    var body: some View {
        TerminalPane(session: session, ink: ink)
            .padding(.horizontal, 12)
            .safeAreaInset(edge: .top, spacing: 0) { topBar }
            .safeAreaInset(edge: .bottom, spacing: 0) { controls }
            .background(ink.bg.ignoresSafeArea())
            .onAppear {
                guard !started else { return }
                started = true
                session.open()
            }
            .modifier(PhotoPicking(asking: $photoAsked) { picked, size, words in
                guard let photo else { return }
                photoToast = photo.actions.sendPhoto(picked, size: size, words: words, session: photo.session,
                                                     subject: photo.subject)
            })
            .onDisappear { session.leave(foregroundLost: false) }
            .onChange(of: scenePhase) { _, phase in
                if phase == .background { session.leave(foregroundLost: true) }
            }
    }

    private var open: Bool { session.phase == .open }

    // MARK: Top bar

    /// Done in a glass capsule, the card's name centred, and its state: the two sides take equal shares of the room
    /// the name leaves, so the name stays centred.
    private var topBar: some View {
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
            Text(session.label)
                .font(.headline)
                .foregroundStyle(ink.fg)
                .lineLimit(1)
                .accessibilityAddTraits(.isHeader)
                .layoutPriority(1)
            Group {
                if let face { TerminalStateChip(face: face, ink: ink) }
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
        }
        .padding(.horizontal, 16)
        .padding(.top, 4)
        .padding(.bottom, 8)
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
            if let toast = photoToast.flatMap({ id in photo?.actions.toasts.first { $0.id == id } }) {
                Text(toast.words)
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
            Button("Open again") { session.open() }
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
        let key: TerminalKey
        let title: String?
        let symbol: String?
        let spoken: String
        /// A key named in words, which reads in the system font; the keys' own names read in mono.
        var worded = false
    }

    /// The key bar's two rows (ruled 2026-12-05): Esc, ^C, Tab, Shift-Tab and next window, then the arrows and Enter.
    private static let rows = [
        [
            KeyFace(key: .escape, title: "esc", symbol: nil, spoken: "Escape"),
            KeyFace(key: .controlC, title: "^C", symbol: nil, spoken: "Control C"),
            KeyFace(key: .tab, title: "tab", symbol: nil, spoken: "Tab"),
            KeyFace(key: .shiftTab, title: "⇧tab", symbol: nil, spoken: "Shift Tab"),
            KeyFace(key: .nextWindow, title: "next window", symbol: nil, spoken: "Next window", worded: true),
        ],
        [
            KeyFace(key: .left, title: nil, symbol: "arrow.left", spoken: "Left arrow"),
            KeyFace(key: .up, title: nil, symbol: "arrow.up", spoken: "Up arrow"),
            KeyFace(key: .down, title: nil, symbol: "arrow.down", spoken: "Down arrow"),
            KeyFace(key: .right, title: nil, symbol: "arrow.right", spoken: "Right arrow"),
            KeyFace(key: .enter, title: "return", symbol: nil, spoken: "Enter", worded: true),
        ],
    ]

    /// Every key in view, each 44 pt or more and off while the terminal is not open. A row whose keys are wider than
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
                Button { session.press(face.key) } label: {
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
                    .foregroundStyle(open ? ink.fg : ink.dim)
                    .padding(.horizontal, 10)
                    .frame(minWidth: max(44, keySide), maxWidth: .infinity, minHeight: max(44, keySide))
                    .background(ink.fg.opacity(0.07), in: .rect(cornerRadius: 12))
                    // The key's edge, as a keycap's.
                    .overlay { RoundedRectangle(cornerRadius: 12).strokeBorder(ink.rule, lineWidth: 1) }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .disabled(!open)
                .accessibilityLabel(face.spoken)
                .accessibilityIdentifier("terminal.key.\(face.key)")
            }
        }
    }

    // MARK: Composer

    /// A text field where autocorrect and dictation work; Send types its whole text into the pane at once, then Enter.
    /// Send is grey and off until there is text and the terminal is open; while it is not open the text stays.
    private var composer: some View {
        let sendable = open && !text.isEmpty
        return HStack(alignment: .bottom, spacing: 8) {
            if photo != nil {
                Button { photoAsked = true } label: {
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
                TextField("Type into the pane", text: $text, axis: .vertical)
                    .lineLimit(1...4)
                    .textInputAutocapitalization(.never)
                    .foregroundStyle(ink.fg)
                    .accessibilityIdentifier("terminal.composer")
                    .padding(.vertical, 12)
                    .frame(minHeight: max(44, keySide))
                Button {
                    if session.send(text) { text = "" }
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
/// next window is whole and the row still spans the screen. An HStack of keys that fill would cut every key to the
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
