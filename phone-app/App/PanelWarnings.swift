// ABOUTME: What the Mac warns of at the head of the list, a line for each: its disk nearly full, a machine it cannot
// ABOUTME: reach, an account that needs a login; and the page each line opens.
import PhonePairing
import SwiftUI

struct PanelWarningLine: View {
    let warning: PanelWarning
    let frame: PanelFrame
    let context: PanelContext
    /// Opens Limits, where an account's login shows.
    let openLimits: () -> Void
    /// Opens a session's tray; nil where no card opens.
    let open: ((String) -> Void)?
    @State private var opened = false
    /// The session picked on the page, whose tray opens once the page is off the screen.
    @State private var picked: String?

    private var ink: PanelInk { context.ink }

    var body: some View {
        Button {
            if case .login = warning { openLimits() } else { opened = true }
        } label: {
            HStack(spacing: 9) {
                Image(systemName: symbol).font(.system(size: 16, weight: .medium)).foregroundStyle(ink.warn).frame(width: 20)
                    .accessibilityHidden(true)
                Text(verbatim: warning.words).panelFont(12.5, .medium).foregroundStyle(ink.fg).panelLineLimit(1)
                Spacer(minLength: 8)
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(ink.dim)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, 12)
            .frame(maxWidth: .infinity, minHeight: 46)
            .background(ink.card, in: .rect(cornerRadius: px(8)))
            .modifier(PanelEdge(kind: .plain, ink: ink))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("panel.warning")
        .sheet(isPresented: $opened, onDismiss: {
            guard let session = picked else { return }
            picked = nil
            open?(session)
        }) { page }
    }

    private var symbol: String {
        switch warning {
        case .lowDisk: "internaldrive"
        case .unreachable: "display"
        case .login: "key"
        }
    }

    @ViewBuilder private var page: some View {
        switch warning {
        case .lowDisk:
            PanelPage(title: warning.words, ink: ink) {
                Section {
                    ForEach(frame.diskWriters, id: \.row.sessionID) { writer in
                        Button {
                            picked = writer.row.sessionID
                            opened = false
                        } label: {
                            HStack(spacing: 8) {
                                Text(verbatim: writer.row.label).foregroundStyle(ink.fg)
                                Spacer(minLength: 8)
                                Text(PanelWords.gigabytes(writer.gigabytes)).monospacedDigit().foregroundStyle(ink.dim)
                                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold))
                                    .foregroundStyle(ink.dim).accessibilityHidden(true)
                            }
                            .frame(minHeight: 44)
                            .contentShape(.rect)
                        }
                        .disabled(open == nil)
                        .accessibilityIdentifier("disk.session")
                    }
                    if frame.diskWriters.isEmpty {
                        Text("No session's folders grew much.").foregroundStyle(ink.dim)
                    }
                } header: {
                    Text("Written most in the last 24 hours").font(.subheadline).foregroundStyle(ink.dim).textCase(nil)
                }
                .listRowBackground(ink.card)
            }
        case .unreachable:
            PanelPage(title: "Machines", ink: ink) {
                ForEach(frame.machines, id: \.name) { machine in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(verbatim: machine.name).foregroundStyle(ink.fg)
                        Text(verbatim: machine.said(now: context.now)).font(.footnote)
                            .foregroundStyle(machine.unreachable == nil ? ink.dim : ink.warn)
                    }
                    .accessibilityElement(children: .combine)
                }
                .listRowBackground(ink.card)
            }
        case .login:
            EmptyView()
        }
    }
}
