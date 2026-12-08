// ABOUTME: What page.html's account strip lets you do from the phone's Limits: switch every session to an account, held
// ABOUTME: to confirm, give one a nickname, add the login Claude Code uses now, and read every account's figures again.
import PhonePairing
import SwiftUI

/// One account's actions: Switch, where an account is active and this one is another that needs no login, and Rename.
struct PanelAccountActions: View {
    let account: PanelAccount
    /// Whether any stored account is active: page.html offers a switch only then.
    let anyActive: Bool
    let actions: PanelActions
    let ink: PanelInk
    @State private var renaming = false
    @State private var alias = ""

    var body: some View {
        if let id = account.id {
            VStack(alignment: .leading, spacing: 8) {
                if anyActive && !account.active && !account.needsLogin {
                    let tile = PanelTileAction(kind: .switchAccount(id), title: "Switch to \(account.name)",
                                               symbol: "arrow.left.arrow.right",
                                               hint: "log every Claude Code session in to \(account.name)",
                                               destructive: true)
                    PanelHoldTile(tile: tile, ink: ink) {
                        actions.send(.switchAccount(id), subject: "Accounts", action: tile.title, heldToConfirm: true)
                    }
                }
                Button {
                    alias = account.alias ?? ""
                    renaming = true
                } label: {
                    Text("Rename").font(.footnote.weight(.medium)).frame(minWidth: 44, minHeight: 44, alignment: .leading)
                        .contentShape(.rect)
                }
                .accessibilityLabel("Rename \(account.name)")
                .accessibilityIdentifier("limits.rename")
            }
            .padding(.top, px(6))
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
}

/// The strip's foot: Add the login Claude Code uses now, while no stored account is it, and read every account again.
struct PanelAccountsFoot: View {
    let loginToAdd: String?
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
