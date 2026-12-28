// ABOUTME: Checks the settings topics in sheet order against the Mac's settings answer.
// ABOUTME: Covers switches that depend on others and settings absent from a partial answer.
import Foundation
import Testing
@testable import PhonePairing

struct PanelTopicSummaryTests {
    @Test func theMacsSettingsGiveOneLinePerTopicInSheetOrder() throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Fixtures/panel-answers/settings-read.http")
        let answer = PanelRequest.settings.read(try HTTPReply.parse(Data(contentsOf: file)))
        guard case let .answered(settings) = answer else {
            Issue.record("The settings sheet reads as \(answer)")
            return
        }

        let lines: [(PanelSettingsTopic, String)] = [
            (.alerts, "Sounds at 40%, macOS notifications"),
            (.waiting, "Sound, notification"),
            (.finished, "Sound, notification, 4 marks"),
            (.taskmaster, "Off"),
            (.look, "Cards, task first, 1.0×"),
            (.onACard, "All 9 shown"),
            (.rows, "Context over 40%, follow the terminals"),
            (.experimental, "Project commands on"),
        ]
        #expect(PanelSettingsTopic.allCases == lines.map(\.0))
        for (topic, line) in lines {
            #expect(topic.summary(of: settings.values) == line)
        }
    }

    @Test func theLineCountsOnlySettingsThatApply() {
        let card: [PanelToggle] = [.showBranch, .showTask, .showTaskActivity, .showTaskAge, .showTaskBar,
                                   .showTaskList, .showModel, .showAgents, .showShells]
        let cases: [(PanelSettingsTopic, [PanelSetting], String)] = [
            (.alerts, [.toggle(.sound, false), .toggle(.notify, true)], "macOS notifications"),
            (.alerts, [.toggle(.sound, false), .toggle(.notify, false)], "Off"),
            (.waiting, [.toggle(.sound, false), .toggle(.soundBlocked, true)], "Nothing"),
            (.waiting, [.toggle(.sound, false), .toggle(.notify, false), .toggle(.focusBlocked, true),
                        .toggle(.returnAfterBlocked, true)], "Brought forward and back"),
            (.onACard, card.map { .toggle($0, $0 != .showTask) }, "4 of 9 shown"),
            (.onACard, card.map { .toggle($0, false) }, "Nothing shown"),
            (.finished, [.toggle(.finishedWash, true)], "1 mark"),
            (.taskmaster, [.toggle(.taskmaster, true), .taskmasterModel(.opus), .wholeNumber(.taskmasterSureness, 80),
                           .wholeNumber(.taskmasterWait, 10)], "On, Opus, 80% sure, after 10 minutes"),
            (.taskmaster, [.toggle(.taskmaster, true), .taskmasterModel(.fable), .wholeNumber(.taskmasterSureness, 95),
                           .wholeNumber(.taskmasterWait, 0)], "On, Fable, 95% sure, at once"),
            (.taskmaster, [.toggle(.taskmaster, false), .wholeNumber(.taskmasterWait, 1)], "Off"),
            (.experimental, [.toggle(.links, true), .projectCommands(.menu)], "Link cards, project commands on"),
            (.experimental, [.toggle(.links, false), .toggle(.commitHeatmap, false), .toggle(.codexMemoryNote, false),
                             .projectCommands(.off)], "All off"),
            (.rows, [.order(.terminal)], "Follow the terminals"),
        ]
        for (topic, settings, line) in cases {
            let values = Dictionary(uniqueKeysWithValues: settings.map { ($0.key, $0) })
            #expect(topic.summary(of: values) == line)
        }
    }

    @Test func howTheTaskmasterDecidesReadsWhetherOrNotItIsOn() {
        let settings: [PanelSetting] = [.toggle(.taskmaster, false), .taskmasterModel(.sonnet),
                                        .wholeNumber(.taskmasterSureness, 85), .wholeNumber(.taskmasterWait, 1)]
        let values = Dictionary(uniqueKeysWithValues: settings.map { ($0.key, $0) })
        #expect(PanelSettingsTopic.taskmasterWay(of: values) == "Sonnet, at least 85% sure, after 1 minute")
        #expect(PanelSettingsTopic.taskmasterWay(of: [:]) == nil)
    }

    @Test func anEmptyAnswerHasNoTopicSummaries() {
        for topic in PanelSettingsTopic.allCases {
            #expect(topic.summary(of: [:]) == nil)
        }
    }
}
