import Testing
@testable import PhonePairing

/// A card, lifted by the Mac for its state, linked with another or a worktree's when it says so.
private func card(_ name: String, lifted: Bool = false, linked: String? = nil, worktreeOf: String? = nil) -> PanelRow {
    PanelRow(sessionID: "id-\(name)", depth: 0, label: name, state: .idle, task: nil, model: nil, context: nil, branch: nil,
             provider: "claude", partner: linked.map { "id-\($0)" }, work: PanelWork(worktreeOf: worktreeOf),
             isLifted: lifted)
}

private func frame(_ cards: PanelRow...) -> PanelFrame { PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: cards)]) }

private func names(moving moved: String, to target: String, in frame: PanelFrame, remembered: [String] = [],
                   byHand: Bool = false) -> [String]? {
    PanelHandOrder.names(moving: "id-\(moved)", to: "id-\(target)", in: frame, remembered: remembered, byHand: byHand)
}

@Test func aDraggedCardTakesThePlaceOfTheOneItIsDroppedOn() {
    let shown = frame(card("a"), card("b"), card("c"))
    #expect(names(moving: "a", to: "c", in: shown) == ["b", "c", "a"])
    #expect(names(moving: "c", to: "a", in: shown) == ["c", "a", "b"])
}

@Test func aClosedSessionAndALiftedCardKeepTheirRememberedPlaces() {
    let shown = frame(card("asks", lifted: true), card("a"), card("b"), card("c"))
    #expect(names(moving: "c", to: "a", in: shown, remembered: ["a", "asks", "closed", "b", "c"])
        == ["asks", "c", "a", "b", "closed"])
    #expect(PanelHandOrder.movable(in: shown) == ["id-a", "id-b", "id-c"])
}

@Test func aWorktreesCardStaysWithItsMainCheckouts() {
    let shown = frame(card("a"), card("a-fix", worktreeOf: "id-a"), card("b"))
    #expect(PanelHandOrder.movable(in: shown) == ["id-a", "id-b"])
    #expect(names(moving: "a-fix", to: "b", in: shown) == nil)
    #expect(names(moving: "b", to: "a", in: shown) == ["b", "a"])
}

@Test func aCardPassesTwoLinkedOnesAtOnceAndALinkedOneLeavesAlone() {
    let shown = frame(card("x"), card("upper", linked: "lower"), card("lower", linked: "upper"), card("y"))
    #expect(names(moving: "x", to: "upper", in: shown) == ["upper", "lower", "x", "y"])
    #expect(names(moving: "y", to: "lower", in: shown) == ["x", "y", "upper", "lower"])
    #expect(names(moving: "upper", to: "y", in: shown) == ["x", "lower", "y", "upper"])
    #expect(names(moving: "lower", to: "upper", in: shown) == ["x", "lower", "upper", "y"])
}

@Test func aLinkedCardDraggedOutOfTheOrderByHandLeavesTheOtherWhereTheMacShowedTheTwo() {
    // The Mac places two linked cards by the lower one's name, whatever it remembers of the upper one's.
    let above = frame(card("x"), card("upper", linked: "lower"), card("lower", linked: "upper"), card("y"))
    #expect(names(moving: "upper", to: "y", in: above, remembered: ["x", "lower", "y"], byHand: true)
        == ["x", "lower", "y", "upper"])
    let below = frame(card("x"), card("y"), card("upper", linked: "lower"), card("lower", linked: "upper"))
    #expect(names(moving: "lower", to: "x", in: below, remembered: ["upper", "x", "y", "lower"], byHand: true)
        == ["lower", "x", "y", "upper"])
}

@Test func aSecondDragBeforeTheFrameShowsTheFirstKeepsBoth() {
    // c went to the top a moment ago, which the Mac remembers and the frame does not show yet.
    let shown = frame(card("a"), card("b"), card("c"))
    #expect(names(moving: "b", to: "a", in: shown, remembered: ["c", "a", "b"], byHand: true) == ["c", "b", "a"])
}

@Test func cardsOfOneNameHaveNoOrderOfTheirOwn() {
    let shown = PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: ["one", "two"].map {
        PanelRow(sessionID: $0, depth: 0, label: "web", state: .idle, task: nil, model: nil, context: nil, branch: nil,
                 provider: "claude")
    })])
    #expect(PanelHandOrder.names(moving: "one", to: "two", in: shown, remembered: [], byHand: false) == nil)
}
