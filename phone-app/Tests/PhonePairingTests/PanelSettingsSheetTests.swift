// ABOUTME: Checks the decisions behind the phone's settings sheet as page.html's sheet makes them: the text size stepper,
// ABOUTME: the guide lines of child rows, when an option row applies, the tick bar's values and the folds kept closed.
import Testing
@testable import PhonePairing

@Test func theTextSizeStepsThroughNineSizesFromTheNearestAndStopsAtEachEnd() {
    let middle = PanelTextSize(nearest: 1.04)
    #expect(middle.value == 1.0)
    #expect(middle.figure == "1.0×")
    #expect(middle.larger?.value == 1.1)
    #expect(middle.larger?.figure == "1.1×")
    #expect(middle.smaller?.value == 0.9)
    #expect(PanelTextSize(nearest: 1.06).value == 1.1)
    // A value past either end reads as that end, which offers no step further.
    let smallest = PanelTextSize(nearest: 0.5)
    #expect(smallest.value == 0.8)
    #expect(smallest.figure == "0.8×")
    #expect(smallest.smaller == nil)
    let largest = PanelTextSize(nearest: 2)
    #expect(largest.value == 1.6)
    #expect(largest.figure == "1.6×")
    #expect(largest.larger == nil)
    #expect(largest.smaller?.value == 1.5)
}

@Test func aChildRowsGuideRunsOnOnlyIntoARowThatHangsFromTheSameParent() {
    // On a card: Branch, Task, Task's four options, Model, Background shells, then its one option.
    let onACard: [String?] = [nil, nil, "show_task", "show_task", "show_task", "show_task", nil, "show_shells"]
    #expect(PanelGuide.guides(onACard) == [nil, nil, .through, .through, .through, .end, nil, .end])
    // When a session waits: two options of two other cards' switches, one row each, then a switch and its option.
    let waits: [String?] = ["sound", "notify", nil, "focus_blocked"]
    #expect(PanelGuide.guides(waits) == [.end, .end, nil, .end])
}

@Test func anOptionRowAppliesWhileTheSwitchItNeedsIsOnOrThePickItNeedsIsNotOff() {
    let commands = PanelSettingNeed.projectCommandsNotOff
    #expect(!commands.isMet(in: ["project_commands": .projectCommands(.off)]))
    #expect(commands.isMet(in: ["project_commands": .projectCommands(.menu)]))
    #expect(commands.isMet(in: ["project_commands": .projectCommands(.card)]))
    #expect(commands.isMet(in: ["project_commands": .projectCommands(.both)]))
    // A Mac whose answer lacks the setting: the row does not apply, as page.html reads a missing key.
    #expect(!commands.isMet(in: [:]))
    let sound = PanelSettingNeed.switchOn(.sound)
    #expect(sound.isMet(in: ["sound": .toggle(.sound, true)]))
    #expect(!sound.isMet(in: ["sound": .toggle(.sound, false)]))
    #expect(!sound.isMet(in: [:]))
}

@Test func aTickBarFillsByItsValueAndSnapsADragToItsStepWithinItsRange() {
    let volume = PanelTickScale(range: 0...1, step: 0.05)
    #expect(volume.fraction(of: 0.4) == 0.4)
    // Twelve steps of 0.05 add up to 0.6000000000000001 in floating point; the bar saves 0.6.
    #expect(volume.nearest(0.62) == 0.6)
    #expect(volume.nearest(1.3) == 1)
    #expect(volume.nearest(-0.2) == 0)
    let cpu = PanelTickScale(range: 25...400, step: 25)
    #expect(cpu.fraction(of: 100) == 0.2)
    #expect(cpu.fraction(of: 500) == 1)
    #expect(cpu.nearest(110) == 100)
    #expect(cpu.nearest(115) == 125)
    // Steps count from the range's start, as page.html's range input counts them.
    let memory = PanelTickScale(range: 0.5...8, step: 0.5)
    #expect(memory.nearest(2.2) == 2)
}

@Test func aDragMovesATickBarsValueByTheFingersTravelFromWhereTheThumbIsDrawn() {
    let warn = PanelTickScale(range: 0...100, step: 5)
    #expect(warn.value(from: 40, draggedBy: 0.2) == 60)
    #expect(warn.value(from: 40, draggedBy: -0.07) == 35)
    #expect(warn.value(from: 40, draggedBy: 0) == 40)
    #expect(warn.value(from: 40, draggedBy: 3) == 100)
    let memory = PanelTickScale(range: 0.5...8, step: 0.5)
    #expect(memory.value(from: 2, draggedBy: 0.2) == 3.5)
    // The Mac keeps memory up to 32 and the bar draws up to 8: the thumb of a 12 sits at the bar's end, and a drag
    // back moves the value from there at once.
    #expect(memory.value(from: 12, draggedBy: -0.1) == 7.5)
    #expect(memory.value(from: 12, draggedBy: -0.2) == 6.5)
    #expect(memory.value(from: 12, draggedBy: 0.1) == 8)
}

@Test func theSheetKeepsOnACardFoldedUntilTheMacSaysOtherwiseAndATapTogglesOnlyItsOwnFold() {
    // A Mac whose answer has no sheet_folds folds the default, as page.html does.
    let unsaid = PanelSheetFolds(saved: nil)
    #expect(!unsaid.isOpen("on_card"))
    #expect(unsaid.toggling("on_card") == [])
    let open = PanelSheetFolds(saved: [])
    #expect(open.isOpen("on_card"))
    #expect(open.toggling("on_card") == ["on_card"])
    let others = PanelSheetFolds(saved: ["rows", "on_card"])
    #expect(!others.isOpen("on_card"))
    #expect(others.toggling("on_card") == ["rows"])
}
