// ABOUTME: The terminal view: the pane fitted to the phone, the key bar and the composer above the keyboard, and why
// ABOUTME: the terminal ended with Open again; leaving the view or the app's foreground closes the terminal at once.
import PhonePairing
import SwiftUI

struct TerminalScreen: View {
    let session: TerminalSession
    let ink: PanelInk
    let done: () -> Void
    @Environment(\.scenePhase) private var scenePhase
    @State private var text = ""
    @State private var started = false
    @ScaledMetric(relativeTo: .body) private var keySide: CGFloat = 44

    var body: some View {
        NavigationStack {
            TerminalPane(session: session, ink: ink)
                .safeAreaInset(edge: .bottom, spacing: 0) { controls }
                .navigationTitle(session.label)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("Done", action: done).accessibilityIdentifier("terminal.done")
                    }
                }
        }
        .onAppear {
            guard !started else { return }
            started = true
            session.open()
        }
        .onDisappear { session.leave(foregroundLost: false) }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { session.leave(foregroundLost: true) }
        }
    }

    private var open: Bool { session.phase == .open }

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
            keyBar
            composer
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(ink.bg)
        .overlay(alignment: .top) { Rectangle().fill(ink.rule).frame(height: 1) }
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
    }

    /// The key bar's two rows (ruled 2026-12-05): Esc, ^C, Tab, Shift-Tab and next window, then the arrows and Enter.
    private static let rows = [
        [
            KeyFace(key: .escape, title: "esc", symbol: nil, spoken: "Escape"),
            KeyFace(key: .controlC, title: "^C", symbol: nil, spoken: "Control C"),
            KeyFace(key: .tab, title: "tab", symbol: nil, spoken: "Tab"),
            KeyFace(key: .shiftTab, title: "⇧tab", symbol: nil, spoken: "Shift Tab"),
            KeyFace(key: .nextWindow, title: "next window", symbol: nil, spoken: "Next window"),
        ],
        [
            KeyFace(key: .left, title: nil, symbol: "arrow.left", spoken: "Left arrow"),
            KeyFace(key: .up, title: nil, symbol: "arrow.up", spoken: "Up arrow"),
            KeyFace(key: .down, title: nil, symbol: "arrow.down", spoken: "Down arrow"),
            KeyFace(key: .right, title: nil, symbol: "arrow.right", spoken: "Right arrow"),
            KeyFace(key: .enter, title: nil, symbol: "return", spoken: "Enter"),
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
                            Image(systemName: symbol).font(.body.weight(.semibold))
                        } else if let title = face.title {
                            Text(title).font(.callout.weight(.semibold).monospaced()).lineLimit(1).fixedSize()
                        }
                    }
                    .foregroundStyle(open ? ink.fg : ink.dim)
                    .padding(.horizontal, 10)
                    .frame(minWidth: max(44, keySide), maxWidth: .infinity, minHeight: max(44, keySide))
                    .background(ink.card, in: .rect(cornerRadius: 10))
                    .overlay { RoundedRectangle(cornerRadius: 10).strokeBorder(ink.rule, lineWidth: 1) }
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
    /// While the terminal is not open Send is off and the text stays.
    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            TextField("Type into the pane", text: $text, axis: .vertical)
                .lineLimit(1...4)
                .textInputAutocapitalization(.never)
                .foregroundStyle(ink.fg)
                .accessibilityIdentifier("terminal.composer")
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .frame(minHeight: max(44, keySide))
                .background(ink.card, in: .rect(cornerRadius: 14))
                .overlay { RoundedRectangle(cornerRadius: 14).strokeBorder(ink.rule, lineWidth: 1) }
            Button {
                if session.send(text) { text = "" }
            } label: {
                Image(systemName: "arrow.up").font(.body.weight(.bold)).foregroundStyle(ink.accentInk)
                    .frame(width: max(44, keySide), height: max(44, keySide))
                    .background(Color.panelOrange, in: .rect(cornerRadius: 14))
            }
            .buttonStyle(.plain)
            .disabled(!open || text.isEmpty)
            .accessibilityLabel("Send")
            .accessibilityIdentifier("terminal.send")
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
