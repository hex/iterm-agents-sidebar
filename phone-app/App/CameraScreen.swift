// ABOUTME: A live camera over a card's tray. The target follows the panel until the tap that sends a shot.
// ABOUTME: A frozen photo keeps its edits in capture pixels, independent of the size and zoom of the view.
import PhonePairing
import SwiftUI

let cameraOrange = Color(.sRGB, red: 1, green: 149.0 / 255, blue: 0)
private let orange = cameraOrange

struct CameraScreen: View {
    let actions: PanelActions
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var target: PanelRow
    @State private var camera = CameraCapture()
    @State private var visible = false
    @State private var ready = false
    @State private var capturing = false
    @State private var problem: String?
    @State private var frozen: CGImage?
    @State private var fullSize = false
    @State private var shots: [CameraUpload] = []
    @State private var terminal: TerminalSession?
    @State private var opened: ShotAnswer?
    @State private var fixtureMarks: Int?
    private let ink = PanelInk(palette: .fixed(dark: true))

    init(target: PanelRow, actions: PanelActions) {
        _target = State(initialValue: target)
        self.actions = actions
    }

    private var current: PanelRow? { actions.cameraRows.first { $0.sessionID == target.sessionID } }

    private var unavailable: String? {
        if actions.uploading { return "Sending" }
        guard let row = current, row.state != .exited else { return "The session ended" }
        if row.state == .blocked { return "Claude is waiting on you" }
        if row.inFront != nil || row.vim == "NORMAL" { return "A program is in front" }
        if row.host != nil { return "The photo stays on this Mac" }
        if !row.offersCamera { return "The session is not reporting to the camera" }
        return nil
    }

    var body: some View {
        VStack(spacing: 8) {
            top
            if let frozen {
                FrozenShot(image: frozen, unavailable: unavailable, retake: { self.frozen = nil }, send: put)
            } else {
                GeometryReader { area in
                    if let fixture = camera.fixture {
                        Image(fixture, scale: 1, label: Text("Fixture photo")).resizable().scaledToFit()
                            .position(x: area.size.width / 2, y: area.size.height / 2)
                    } else {
                        CameraCapture.Preview(camera: camera)
                            .aspectRatio(area.size.width > area.size.height ? 4.0 / 3 : 3.0 / 4, contentMode: .fit)
                            .clipped()
                            .position(x: area.size.width / 2, y: area.size.height / 2)
                    }
                }
                    .overlay {
                        if let problem {
                            Text(problem).padding().glass(in: .rect(cornerRadius: 16), interactive: false)
                        }
                    }
                    .overlay(alignment: .bottom) {
                        if let shot = shots.last(where: { !$0.dismissed }) {
                            TimelineView(.periodic(from: .now, by: 1)) { tick in
                                strip(shot, now: tick.date)
                            }
                            .id(shot.id)
                            .padding(12)
                        }
                    }
                controls
            }
        }
        .background(Color.black.ignoresSafeArea())
        .foregroundStyle(.white)
        .preferredColorScheme(.dark)
        .buttonStyle(.plain)
        .overlay(alignment: .top) {
            if let toast = actions.toasts.last(where: { $0.action == "Send" && $0.outcome != nil }) {
                Text(verbatim: toast.words).padding().glass(in: .capsule, interactive: false)
                    .padding(.top, 52).onTapGesture { actions.dismiss(toast.id) }
            }
        }
        .overlay {
            if let opened {
                let screen = ShotAnswerScreen(answer: opened, back: { self.opened = nil })
                if let fixtureMarks {
                    screen.accessibilityElement(children: .contain)
                        .accessibilityIdentifier("camera.answer.marks.\(fixtureMarks)")
                } else {
                    screen
                }
            }
        }
        .fullScreenCover(item: $terminal) { session in
            TerminalScreen(session: session, ink: ink, face: nil, photo: nil) { terminal = nil }
        }
        .onChange(of: actions.cameraRows) { _, _ in shots.forEach(actions.follow) }
        .onChange(of: shots.map(\.upload)) { _, _ in shots.forEach(actions.follow) }
        .onAppear { visible = true }
        .onDisappear { visible = false; camera.stop() }
        .onChange(of: visible && phase != .background && terminal == nil) { _, active in
            ready = false
            if active {
                camera.start { error in
                    problem = error
                    ready = error == nil
                }
            } else {
                camera.stop()
            }
        }
    }

    private var top: some View {
        HStack {
            Menu {
                let selected = current ?? target
                Button { target = selected } label: { Label(selected.label, systemImage: "checkmark") }
                ForEach(actions.cameraRows.filter { $0.offersCamera && $0.sessionID != target.sessionID },
                        id: \.sessionID) { row in
                    Button(row.label) { target = row }
                }
            } label: {
                HStack(spacing: 8) {
                    RoundedRectangle(cornerRadius: 4).fill(orange).frame(width: 14, height: 14)
                    Text((current ?? target).label).lineLimit(1)
                    Image(systemName: "chevron.down").foregroundStyle(.secondary)
                }
                .font(.subheadline.weight(.semibold))
                .padding(.horizontal, 12).frame(minHeight: 44).glass(in: .capsule)
            }
            Spacer()
            Button {
                for shot in shots { shot.reading?.cancel() }
                shots.removeAll()
                dismiss()
            } label: {
                Image(systemName: "xmark").frame(width: 44, height: 44).glass(in: .circle)
            }
            .accessibilityLabel("Close camera")
        }
        .padding(.horizontal, 16)
    }

    private var controls: some View {
        VStack(spacing: 8) {
            Button { fullSize.toggle() } label: {
                Text(fullSize ? "Full size on" : "Full size off")
                    .font(.footnote.weight(.semibold))
                    .padding(.horizontal, 14).padding(.vertical, 7)
                    .foregroundStyle(fullSize ? .black : .white)
                    .background(fullSize ? orange : Color(uiColor: .secondarySystemBackground), in: Capsule())
                    .frame(minHeight: 44).contentShape(Rectangle())
            }
            HStack {
                Color(white: 0.18)
                    .frame(width: 44, height: 44)
                    .overlay {
                        if let data = shots.last?.jpeg, let image = UIImage(data: data) {
                            Image(uiImage: image).resizable().scaledToFill()
                        }
                    }
                    .clipShape(.rect(cornerRadius: 9))
                    .overlay(RoundedRectangle(cornerRadius: 9).stroke(.white.opacity(0.6)))
                    .accessibilityLabel("Last shot")
                Spacer()
                Button {
                    capturing = true
                    camera.take { image in
                        capturing = false
                        problem = image == nil ? "The camera could not take the photo." : nil
                        frozen = image
                    }
                } label: {
                    Circle().strokeBorder(.white, lineWidth: 4)
                        .overlay { Circle().fill(.white).padding(7) }
                        .frame(width: 70, height: 70)
                }
                .accessibilityLabel("Take photo")
                .disabled(!ready || capturing)
                Spacer()
                Button { camera.flip() } label: {
                    Image(systemName: "camera.rotate.fill").frame(width: 44, height: 44).glass(in: .circle)
                }
                .accessibilityLabel("Flip camera")
                .disabled(capturing)
            }
            .padding(.horizontal, 34)
        }
        .padding(.vertical, 12)
        .background(.black)
    }

    private func put(_ canvas: ShotCanvas) {
        guard let row = current, ShotStrip.canPutInPrompt(row, uploading: actions.uploading),
              let session = PanelSessionID(row.sessionID),
              let shot = actions.sendShot(canvas, size: fullSize ? .full : .fitted, session: session, subject: row.label)
        else { return }
        let result = ShotStrip.adding(shot, to: shots)
        for dropped in result.dropped { dropped.reading?.cancel() }
        shots = result.kept
        fullSize = false
        frozen = nil
    }

    @ViewBuilder private func strip(_ shot: CameraUpload, now: Date) -> some View {
        let row = actions.cameraRow(shot)
        let state = shot.strip(row, now: now)
        switch state.line {
        case .answer:
            ShotAnswerCard(shot: shot, now: now, open: { answer in
                if camera.fixture != nil, case let .answered(reply) = shot.reply {
                    // Count the shapes ShotAnswer draws at the sent size, including any caption pills.
                    fixtureMarks = ShotMarks(reply.marks, pixels: answer.image.size).shapes.count
                }
                opened = answer
            }, retry: {
                if let at = state.last?.at { actions.readShot(shot, at: at) }
            })
        case let .message(words, detail):
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 10) {
                    if let data = shot.jpeg, let image = UIImage(data: data) {
                        Image(uiImage: image).resizable().scaledToFill().frame(width: 44, height: 58)
                            .clipShape(.rect(cornerRadius: 7))
                    }
                    VStack(alignment: .leading, spacing: 3) {
                        Text(verbatim: row?.label ?? shot.subject).font(.caption).foregroundStyle(.secondary)
                        Text(verbatim: words).font(.subheadline.weight(.semibold))
                        if let detail { Text(verbatim: detail).font(.caption).foregroundStyle(.secondary) }
                    }
                    Spacer(minLength: 0)
                    Button { shot.dismissed = true } label: {
                        Image(systemName: "xmark").frame(width: 44, height: 44)
                    }
                    .accessibilityLabel("Dismiss shot")
                }
                HStack {
                    if state.actions.contains(.send) {
                        Button { actions.sendEnter(shot) } label: {
                            HStack {
                                if state.holding || shot.send == .inFlight { ProgressView().tint(.black) }
                                Text("Send")
                            }
                            .padding(.horizontal, 18).frame(height: 44)
                            .foregroundStyle(.black).background(orange, in: .rect(cornerRadius: 12))
                        }
                        .accessibilityIdentifier("camera.send")
                        .disabled(!state.sendLive).opacity(state.sendLive ? 1 : 0.45)
                    }
                    if state.actions.contains(.terminal), let pane = row?.tmuxPane {
                        Button("Terminal") {
                            terminal = actions.terminal(on: pane, label: row?.label ?? shot.subject)
                        }
                        .padding(.horizontal, 16).frame(height: 44).glass(in: .capsule)
                    }
                    if state.actions.contains(.retake) {
                        Button("Retake") {
                            shot.dismissed = true
                            if let row { target = row }
                        }
                        .padding(.horizontal, 16).frame(height: 44).glass(in: .capsule)
                    }
                }
                .font(.subheadline.weight(.semibold))
            }
            .padding(12).background(.ultraThinMaterial, in: .rect(cornerRadius: 16))
        }
    }
}

private struct FrozenShot: View {
    private struct Field {
        let index: Int?
        let point: CGPoint
        var text: String
    }

    let unavailable: String?
    let retake: () -> Void
    let send: (ShotCanvas) -> Void
    @State private var canvas: ShotCanvas
    @State private var captions: [Int: CGImage] = [:]
    @State private var drawing = true
    @State private var stroke: [CGPoint] = []
    @State private var field: Field?
    @State private var warning: String?
    @State private var zoom: CGFloat = 1
    @State private var initialZoom: CGFloat = 1
    @State private var moving: Field?
    @State private var anchor = UnitPoint.center
    @GestureState private var pinching = false
    @FocusState private var typing: Bool

    init(image: CGImage, unavailable: String?, retake: @escaping () -> Void, send: @escaping (ShotCanvas) -> Void) {
        _canvas = State(initialValue: ShotCanvas(image))
        self.unavailable = unavailable
        self.retake = retake
        self.send = send
    }

    private var width: CGFloat { CGFloat(canvas.frozen.width) }
    private var height: CGFloat { CGFloat(canvas.frozen.height) }

    var body: some View {
        VStack(spacing: 8) {
            GeometryReader { area in
                let scale = min(area.size.width / width, area.size.height / height)
                ZStack(alignment: .topLeading) {
                    Image(decorative: canvas.frozen, scale: 1).resizable()
                    ForEach(canvas.items.indices, id: \.self) { index in
                        switch canvas.items[index] {
                        case let .stroke(points): line(points, scale)
                        case let .text(_, position):
                            if let image = captions[index], field?.index != index {
                                Image(decorative: image, scale: 1).resizable()
                                    .frame(width: CGFloat(image.width) * scale, height: CGFloat(image.height) * scale)
                                    .offset(x: position.x * scale, y: position.y * scale)
                            }
                        }
                    }
                    if !stroke.isEmpty { line(stroke, scale) }
                }
                .frame(width: width * scale, height: height * scale)
                .clipped()
                .contentShape(Rectangle())
                .gesture(edit(scale))
                .simultaneousGesture(MagnifyGesture()
                    .updating($pinching) { _, flag, _ in flag = true }
                    .onChanged { value in
                        stroke = []
                        anchor = value.startAnchor
                        zoom = min(4, max(1, value.magnification * initialZoom))
                    }
                    .onEnded { _ in initialZoom = zoom })
                .scaleEffect(zoom, anchor: anchor)
                .position(x: area.size.width / 2, y: area.size.height / 2)
                if let field {
                    let size = CGSize(width: width * scale, height: height * scale)
                    let x = (area.size.width - size.width) / 2 + field.point.x * scale * zoom
                        + anchor.x * size.width * (1 - zoom)
                    let y = (area.size.height - size.height) / 2 + field.point.y * scale * zoom
                        + anchor.y * size.height * (1 - zoom)
                    let span = min(area.size.width, max(160, size.width * 0.6 * zoom))
                    TextField("Text", text: Binding(get: { self.field?.text ?? "" }, set: { self.field?.text = $0 }),
                              axis: .vertical)
                        .lineLimit(1...3).textFieldStyle(.roundedBorder).focused($typing)
                        .frame(width: span)
                        .offset(x: max(0, min(x, area.size.width - span)), y: max(0, min(y, area.size.height - 90)))
                        .onAppear { typing = true }
                }
            }
            .clipped()
            if let warning { Text(warning).font(.footnote).foregroundStyle(orange) }
            if field != nil {
                input
            } else {
                tools
                if let unavailable { Text(unavailable).font(.footnote) }
                HStack(spacing: 10) {
                    Button("Retake", action: retake)
                        .padding(.horizontal, 16).frame(height: 48).glass(in: .rect(cornerRadius: 14))
                    Button { send(canvas) } label: {
                        Text("Put in prompt").frame(maxWidth: .infinity, minHeight: 48)
                            .foregroundStyle(.black).background(orange, in: .rect(cornerRadius: 14))
                    }
                    .disabled(unavailable != nil)
                    .opacity(unavailable == nil ? 1 : 0.4)
                }
                .font(.subheadline.weight(.semibold))
                .padding(.horizontal, 16).padding(.bottom, 12)
            }
        }
    }

    private func line(_ points: [CGPoint], _ scale: CGFloat) -> some View {
        let weight = max(width, height) * 0.008 * scale
        return Path { path in
            path.addLines(points.map { CGPoint(x: $0.x * scale, y: $0.y * scale) })
            if points.count == 1 { path.addLine(to: path.currentPoint ?? .zero) }
        }
        .stroke(orange, style: StrokeStyle(lineWidth: weight, lineCap: .round, lineJoin: .round))
    }

    private var tools: some View {
        HStack(spacing: 10) {
            tool("Draw", "circle.fill", drawing, canvas.drawSpent) { drawing = true }
            tool("Text", "textformat", !drawing, canvas.textSpent) { drawing = false }
            tool("Undo", "arrow.uturn.backward", false, canvas.items.isEmpty) {
                canvas.undo()
                captions[canvas.items.count] = nil
            }
        }
    }

    private func tool(_ title: String, _ symbol: String, _ selected: Bool, _ spent: Bool,
                      action: @escaping () -> Void) -> some View {
        Button { warning = nil; action() } label: {
            Label(title, systemImage: symbol).font(.footnote.weight(.semibold))
                .padding(.horizontal, 12).frame(minHeight: 44)
                .foregroundStyle(selected ? .black : .white)
                .background(selected ? orange : Color.clear, in: .rect(cornerRadius: 12))
                .glass(in: .rect(cornerRadius: 12))
        }
        .disabled(spent).opacity(spent ? 0.4 : 1)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private func hit(_ point: CGPoint) -> Int? {
        canvas.items.indices.reversed().first { index in
            guard case let .text(_, origin) = canvas.items[index], let image = captions[index] else { return false }
            return CGRect(x: origin.x, y: origin.y, width: CGFloat(image.width), height: CGFloat(image.height)).contains(point)
        }
    }

    private func edit(_ scale: CGFloat) -> some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { drag in
                guard !pinching, field == nil else { return }
                let point = CGPoint(x: min(width, max(0, drag.location.x / scale)),
                                    y: min(height, max(0, drag.location.y / scale)))
                if moving == nil, !drawing || canvas.textSpent,
                   let index = hit(CGPoint(x: drag.startLocation.x / scale, y: drag.startLocation.y / scale)),
                   case let .text(text, position) = canvas.items[index] {
                    moving = Field(index: index, point: position, text: text)
                }
                if let moving, let index = moving.index {
                    let origin = CGPoint(x: moving.point.x + drag.translation.width / scale,
                                         y: moving.point.y + drag.translation.height / scale)
                    apply(canvas.editText(at: index, to: moving.text, position: bounded(origin, captions[index])))
                } else if drawing && !canvas.drawSpent {
                    stroke.append(point)
                }
            }
            .onEnded { drag in
                defer { stroke = []; moving = nil }
                guard !pinching, field == nil else { return }
                if drawing && moving == nil {
                    if !stroke.isEmpty { apply(canvas.addStroke(stroke)) }
                } else if hypot(drag.translation.width, drag.translation.height) < 5 {
                    let point = CGPoint(x: drag.startLocation.x / scale, y: drag.startLocation.y / scale)
                    guard moving != nil || !canvas.textSpent else { return }
                    if let moving, let index = moving.index, case let .text(text, position) = canvas.items[index] {
                        field = Field(index: index, point: position, text: text)
                    } else {
                        field = Field(index: nil, point: point, text: "")
                    }
                    warning = nil
                }
            }
    }

    private func bounded(_ point: CGPoint, _ image: CGImage?) -> CGPoint {
        CGPoint(x: max(0, min(point.x, width - CGFloat(image?.width ?? 0))),
                y: max(0, min(point.y, height - CGFloat(image?.height ?? 0))))
    }

    private var input: some View {
        HStack {
            Button("Cancel") { field = nil; warning = nil }.frame(minHeight: 44)
            Spacer()
            Text("\(field?.text.count ?? 0)/80").foregroundStyle(.secondary)
            Spacer()
            Button("Done", action: saveText).frame(minHeight: 44)
                .disabled(field?.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty != false)
        }
        .padding(.horizontal)
    }

    private func saveText() {
        guard let field else { return }
        let text = field.text
        guard text.count <= 80 else { apply(.characterLimit); return }
        guard let preview = canvas.textPreview(text) else { apply(.lineLimit); return }
        let point = bounded(field.point, preview)
        let index = field.index ?? canvas.items.count
        let result = field.index == nil ? canvas.addText(text, at: point) : canvas.editText(at: index, to: text, position: point)
        apply(result)
        if result == .applied {
            captions[index] = preview
            self.field = nil
        }
    }

    private func apply(_ edit: ShotCanvas.Edit) {
        switch edit {
        case .applied: warning = nil
        case .thinned: warning = "Stroke reduced to 2,000 points"
        case .lineLimit: warning = "Use up to 3 lines"
        case .characterLimit: warning = "Use up to 80 characters"
        case .strokeLimit: warning = "Up to 200 strokes"
        case .textLimit: warning = "Up to 12 text items"
        case .emptyStroke, .noSuchText: warning = "Try the edit again"
        }
    }
}
