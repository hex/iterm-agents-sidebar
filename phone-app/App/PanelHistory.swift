// ABOUTME: The Mac's History sessions on the phone, as page.html's History tab lists them: read from the Mac when the
// ABOUTME: page opens, newest first, each a conversation with no card now that a tap opens again in a new tab on the Mac.
import PhonePairing
import SwiftUI

struct PanelHistoryView: View {
    let actions: PanelActions
    @State private var reading: PanelPastReading?
    @State private var failed = false

    var body: some View {
        List {
            if let reading {
                if reading.rows.isEmpty {
                    Text("No conversation written to lately is without a card.").foregroundStyle(.secondary)
                }
                Section {
                    ForEach(Array(reading.rows.enumerated()), id: \.offset) { _, row in
                        Button { reopen(row) } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(row.title ?? row.name).foregroundStyle(.primary)
                                HStack(spacing: 4) {
                                    Text(row.name)
                                    Text("·")
                                    Text(Date(timeIntervalSince1970: Double(row.at)), format: .relative(presentation: .named))
                                }
                                .font(.footnote).foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity, minHeight: panelSheetTarget, alignment: .leading)
                            .contentShape(.rect)
                        }
                        .accessibilityHint("Opens it again in a new tab on the Mac.")
                        .accessibilityIdentifier("history.row")
                    }
                } footer: {
                    Text("Conversations written to lately that have no card. A tap opens one again on the Mac.")
                }
            } else if failed {
                Text("The phone could not read the Mac's History.").foregroundStyle(.secondary)
                panelSheetButton("Read it again", action: load)
            } else {
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Reading the Mac's History…").foregroundStyle(.secondary)
                }
                .frame(minHeight: 44)
            }
        }
        .navigationTitle("History")
        .task { load() }
    }

    private func load() {
        failed = false
        actions.send(.past, subject: "History", action: "Read History", quietWhenAccepted: true,
                     answered: { reading = $0 }, ended: { if reading == nil { failed = true } })
    }

    private func reopen(_ row: PanelPastRow) {
        actions.send(.reopen(row), subject: row.title ?? row.name, action: "Reopen")
    }
}
