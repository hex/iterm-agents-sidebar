// ABOUTME: What page.html's account strip lets you do from the phone's Limits: switch every session to an account, held
// ABOUTME: to confirm, give one a nickname, add the login Claude Code uses now, and read every account's figures again.
import PhonePairing
import SwiftUI

/// An account's Rename, on its card's head line: a nickname typed in an alert, sent as it is saved.
struct PanelAccountRename: View {
    let account: PanelAccount
    /// What the Mac's store keeps the account under, which the rename names.
    let id: String
    let actions: PanelActions
    @State private var renaming = false
    @State private var alias = ""

    var body: some View {
        Button {
            alias = account.alias ?? ""
            renaming = true
        } label: {
            Text("Rename").panelFont(10, .medium)
                .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                .contentShape(.rect)
        }
        // The head line is shorter than a tap: the button keeps its 44 pt and lets the line keep its height.
        .padding(.vertical, -10)
        .accessibilityLabel("Rename \(account.name)")
        .accessibilityIdentifier("limits.rename")
        .alert("Rename \(account.name)", isPresented: $renaming) {
            TextField("Nickname", text: $alias).accessibilityIdentifier("limits.alias")
            Button("Save") {
                actions.send(.renameAccount(id, alias: alias), subject: "Accounts", action: "Rename \(account.name)")
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("An empty nickname goes back to the account's own name.")
        }
    }
}

/// The held Switch on an account's card: a row that logs every Claude Code session in to the account.
struct PanelAccountSwitch: View {
    let account: PanelAccount
    /// What the Mac's store keeps the account under, which the switch names.
    let id: String
    let actions: PanelActions
    let ink: PanelInk

    var body: some View {
        let tile = PanelTileAction(kind: .switchAccount(id), title: "Switch to \(account.name)",
                                   symbol: "arrow.left.arrow.right",
                                   hint: "log every Claude Code session in to \(account.name)", destructive: true)
        PanelHoldTile(tile: tile, ink: ink, look: .row) {
            actions.send(.switchAccount(id), subject: "Accounts", action: tile.title, heldToConfirm: true)
        }
    }
}

/// The strip's foot: Add the login Claude Code uses now, while no stored account is it, or that it has none, and read
/// every account again.
struct PanelAccountsFoot: View {
    let loginToAdd: String?
    /// Claude Code on the Mac has no login to add.
    let lacksLogin: Bool
    let actions: PanelActions

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let login = loginToAdd {
                Button("Add \(login)") {
                    actions.send(.addAccount, subject: "Accounts", action: "Add \(login)")
                }
                .frame(minHeight: 44)
                .accessibilityHint("Stores this login so the panel can meter it and switch to it.")
                .accessibilityIdentifier("limits.add")
            } else if lacksLogin {
                Text("Claude Code on the Mac has no login to add. Run claude there and log in first.")
                    .fontWeight(.regular)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("limits.noLogin")
            }
            Button("Read every account now") {
                actions.send(.readAccounts, subject: "Accounts", action: "Read every account")
            }
            .frame(minHeight: 44)
            .accessibilityIdentifier("limits.read")
        }
        .font(.subheadline.weight(.medium))
    }
}
