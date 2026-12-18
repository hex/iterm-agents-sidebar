// ABOUTME: Checks what an account's card on Limits offers beside its meters: the held Switch, as page.html's account strip
// ABOUTME: offers it, decided from the accounts alone.
import Testing
@testable import PhonePairing

private func account(_ name: String, id: String? = nil, active: Bool = false, needsLogin: Bool = false) -> PanelAccount {
    PanelAccount(id: id, name: name, active: active, fiveHour: nil, sevenDay: nil, models: [], needsLogin: needsLogin)
}

@Test func anAccountOffersSwitchOnlyWhenItIsAnotherStoredAccountThatNeedsNoLoginWhileOneIsActive() {
    let work = account("work", id: "acct-1", active: true)
    let spare = account("spare", id: "acct-2")
    let old = account("old", id: "acct-3", needsLogin: true)
    let unnamed = account("unnamed")
    let accounts = [work, spare, old, unnamed]
    #expect(accounts.map { $0.offersSwitch(among: accounts) } == [false, true, false, false])
    // With no stored account active, page.html offers no switch at all.
    let idle = [account("work", id: "acct-1"), account("spare", id: "acct-2")]
    #expect(idle.map { $0.offersSwitch(among: idle) } == [false, false])
}
