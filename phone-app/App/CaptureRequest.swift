// ABOUTME: Simulator builds only: a launch that names a screen and a /live frame draws that screen from them, with no
// ABOUTME: Face ID, Mac or socket, so a UI test can photograph every screen; device builds compile none of it.
#if targetEnvironment(simulator)
import Foundation
import PhonePairing

struct CaptureRequest {
    let screen: PairingFlow.Screen
    let frame: PanelFrame?
    let now: Double?
    let pick: PanelPick?
    /// The frame as gone stale ("stale"), from a Mac that stopped answering ("unreachable"), or read again after a
    /// refused frame and a lock ("relocked").
    let status: String?
    /// The card whose tray opens at launch, by session id.
    let tray: String?
    /// The Mac's answer to GET /settings, which opens the settings sheet at launch.
    let settings: PanelSettings?
    /// The Mac's answer to GET /taskmaster, which opens the taskmaster's page at launch.
    let week: PanelTaskmasterWeek?
    /// The breakdowns the Mac answered POST /context with, by session id.
    let contexts: [String: PanelContextReading]
    /// The Mac's answer to GET /activity.
    let activity: PanelActivityWeek?
    /// A toast as a request's outcome draws it: sending, accepted, declined, draft, notSent, noAnswer or unexpected.
    let toast: String?
    /// The destructive tile drawn held, by its title.
    let hold: String?
    /// Whether the spoken conversation is over the panel, at the moment VoiceCapture reads from CAPTURE_VOICE.
    let talking: Bool
    /// The voice switch as the settings sheet draws it: off, working, downloading, on, refused or removal.
    let voiceSwitch: VoiceSwitch.State?

    /// CAPTURE_SCREEN names the screen; the panel's also take CAPTURE_FRAME (a frame's JSON), CAPTURE_NOW (epoch
    /// seconds), CAPTURE_PICK ("limits") and CAPTURE_STATUS ("stale", "unreachable" or "relocked"); confirm takes
    /// CAPTURE_NUMBER, the outcomes CAPTURE_DETAIL.
    static func fromLaunch() -> CaptureRequest? {
        let environment = ProcessInfo.processInfo.environment
        guard let name = environment["CAPTURE_SCREEN"] else { return nil }
        let detail = environment["CAPTURE_DETAIL"] ?? ""
        let screen: PairingFlow.Screen = switch name {
        case "scan": .scan(nil)
        case "connecting": .connecting
        case "number": .confirm(environment["CAPTURE_NUMBER"] ?? "")
        case "outcome": .scanAgain(detail)
        case "locked": .locked
        case "unlockAgain": .unlockAgain(detail)
        case "panel": .panel
        default: fatalError("CAPTURE_SCREEN names no screen: \(name)")
        }
        var frame: PanelFrame?
        if let json = environment["CAPTURE_FRAME"] {
            do {
                guard case let .snapshot(decoded) = try PanelEvent.decode("data: " + json) else {
                    fatalError("CAPTURE_FRAME is not a snapshot")
                }
                frame = decoded
            } catch {
                fatalError("CAPTURE_FRAME was refused: \(error)")
            }
        }
        let pick: PanelPick? = environment["CAPTURE_PICK"].map { name in
            guard name == "limits" else { fatalError("CAPTURE_PICK names no pick: \(name)") }
            return .limits
        }
        let status = environment["CAPTURE_STATUS"]
        if let status, !["stale", "unreachable", "relocked"].contains(status) {
            fatalError("CAPTURE_STATUS is none of stale, unreachable, relocked: \(status)")
        }
        let settings = answer("CAPTURE_SETTINGS", to: PanelRequest.settings, in: environment)
        let week = answer("CAPTURE_WEEK", to: PanelRequest.taskmasterWeek, in: environment)
        let contexts = environment["CAPTURE_CONTEXT"].map(contextReadings) ?? [:]
        let activity = environment["CAPTURE_ACTIVITY"].map { json in
            guard let read = PanelActivityWeek(Data(json.utf8)) else { fatalError("CAPTURE_ACTIVITY is no report the app reads") }
            return read
        }
        let toast = environment["CAPTURE_TOAST"]
        if let toast, Self.toast(toast) == nil && toast != "sending" {
            fatalError("CAPTURE_TOAST names no toast: \(toast)")
        }
        let voiceSwitch: VoiceSwitch.State? = environment["CAPTURE_VOICE_SWITCH"].map { name in
            switch name {
            case "off": .off
            case "working": .working(to: true)
            case "downloading": .downloading(0.42)
            case "on": .on
            case "refused": .refused("Allow microphone access for Agents Sidebar in Settings.", on: false, opensSettings: true)
            case "removal":
                .refused("Voice is off here. The Mac hasn't confirmed removal and may still list this device. "
                    + "We'll try again each time you unlock the app.", on: false, opensSettings: false)
            default: fatalError("CAPTURE_VOICE_SWITCH names no state: \(name)")
            }
        }
        return CaptureRequest(screen: screen, frame: frame, now: environment["CAPTURE_NOW"].flatMap(Double.init),
                              pick: pick, status: status, tray: environment["CAPTURE_TRAY"], settings: settings, week: week,
                              contexts: contexts, activity: activity, toast: toast, hold: environment["CAPTURE_HOLD"],
                              talking: environment["CAPTURE_VOICE"] != nil, voiceSwitch: voiceSwitch)
    }

    /// The Mac's answer to `request` that the launch carries as JSON under `name`; nil when it carries none.
    private static func answer<Answer>(_ name: String, to request: PanelRequest<Answer>,
                                       in environment: [String: String]) -> Answer? {
        guard let json = environment[name] else { return nil }
        let body = Data(json.utf8)
        let head = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
            + "Connection: close\r\n\r\n"
        do {
            guard case let .answered(answer) = request.read(try HTTPReply.parse(Data(head.utf8) + body)) else {
                fatalError("\(name) is not an answer the app reads")
            }
            return answer
        } catch {
            fatalError("\(name) is not a reply: \(error)")
        }
    }

    /// `{"<session id>": {"at": <epoch seconds>, "context": <the breakdown>}}`.
    private static func contextReadings(_ json: String) -> [String: PanelContextReading] {
        guard let read = (try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: [String: Any]] else {
            fatalError("CAPTURE_CONTEXT is not an object of objects")
        }
        return read.mapValues { reading in
            guard let at = reading["at"] as? Double, let context = reading["context"],
                  let data = try? JSONSerialization.data(withJSONObject: context),
                  let breakdown = PanelContextBreakdown(data) else { fatalError("CAPTURE_CONTEXT has no breakdown the app reads") }
            return .read(breakdown, at: at)
        }
    }

    /// The outcome a capture's toast shows, worded as a real request's result would be.
    static func toast(_ name: String) -> PanelOutcome? {
        let action = "/compact"
        return switch name {
        case "accepted": PanelOutcome.of(PanelResult.answered(PanelDone()), action: action)
        case "draft":
            PanelOutcome.of(PanelResult<PanelDone>.refused(.draft(
                "Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)")), action: action)
        case "declined":
            PanelOutcome.of(PanelResult<PanelDone>.refused(.declined("cache is waiting on you")), action: action)
        case "notSent":
            PanelOutcome.of(PanelResult<PanelDone>.notSent("The Mac's panel is not running."), action: action)
        case "noAnswer":
            PanelOutcome.of(PanelResult<PanelDone>.noAnswer("The Mac's panel did not answer in time."), action: action)
        case "unexpected":
            PanelOutcome.of(PanelResult<PanelDone>.unexpected(.unexpectedFields(["error"])), action: action)
        default: nil
        }
    }
}
#endif
