// ABOUTME: The phone camera's preview and upright stills. The capture queue owns the session and lens changes.
// ABOUTME: Permission can arrive after the camera closes, so only a visible camera starts its session.
import AVFoundation
import CoreImage
import SwiftUI

final class CameraCapture: NSObject, AVCapturePhotoCaptureDelegate, @unchecked Sendable {
    let fixture: CGImage? = {
        #if targetEnvironment(simulator)
        if let encoded = ProcessInfo.processInfo.environment["CAMERA_FIXTURE_JPEG"],
           let data = Data(base64Encoded: encoded) {
            return UIImage(data: data)?.cgImage
        }
        #endif
        return nil
    }()

    private let session = AVCaptureSession()
    private let output = AVCapturePhotoOutput()
    private let queue = DispatchQueue(label: "agents-sidebar.phone.camera")
    private var active = false
    private var input: AVCaptureDeviceInput?
    private var report: (@MainActor @Sendable (String?) -> Void)?
    private var shutter: (@MainActor @Sendable (CGImage?) -> Void)?

    func start(_ status: @escaping @MainActor @Sendable (String?) -> Void) {
        queue.async { [self] in
            active = true
            report = status
            if fixture != nil {
                message(nil)
                return
            }
            guard AVCaptureDevice.default(for: .video) != nil else {
                message("A camera is unavailable.")
                return
            }
            switch AVCaptureDevice.authorizationStatus(for: .video) {
            case .authorized:
                configure()
            case .notDetermined:
                AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
                    guard let self else { return }
                    queue.async { [self] in
                        if granted { configure() } else { message("Camera access was denied.") }
                    }
                }
            case .denied, .restricted:
                message("Allow camera access in Settings to take photos for a session")
            @unknown default:
                message("Camera authorization could not be read.")
            }
        }
    }

    private func message(_ text: String?) {
        guard active, let report else { return }
        Task { @MainActor in report(text) }
    }

    func stop() {
        queue.async { [self] in
            active = false
            report = nil
            if session.isRunning { session.stopRunning() }
        }
    }

    func flip() {
        queue.async { [self] in
            guard active, fixture == nil, shutter == nil else { return }
            configure(position: input?.device.position == .front ? .back : .front)
        }
    }

    private func configure(position: AVCaptureDevice.Position? = nil) {
        guard active else { return }
        if input == nil || position != nil {
            guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: position ?? .back),
                  let next = try? AVCaptureDeviceInput(device: device) else {
                message("A camera is unavailable.")
                return
            }
            session.beginConfiguration()
            session.sessionPreset = .photo
            if let input { session.removeInput(input) }
            guard session.canAddInput(next) else {
                if let input { session.addInput(input) }
                session.commitConfiguration()
                message("The session refused the video input.")
                return
            }
            session.addInput(next)
            if input == nil {
                guard session.canAddOutput(output) else {
                    session.removeInput(next)
                    session.commitConfiguration()
                    message("The session refused the photo output.")
                    return
                }
                session.addOutput(output)
            }
            input = next
            if let size = device.activeFormat.supportedMaxPhotoDimensions.last {
                output.maxPhotoDimensions = size
            }
            session.commitConfiguration()
        }
        if !session.isRunning { session.startRunning() }
        message(session.isRunning ? nil : "The camera session could not start.")
    }

    func take(_ receive: @escaping @MainActor @Sendable (CGImage?) -> Void) {
        queue.async { [self] in
            if active, let fixture {
                Task { @MainActor in receive(fixture) }
                return
            }
            guard active, session.isRunning, shutter == nil, let device = input?.device,
                  let connection = output.connection(with: .video) else {
                Task { @MainActor in receive(nil) }
                return
            }
            shutter = receive
            let rotation = AVCaptureDevice.RotationCoordinator(device: device, previewLayer: nil)
            let angle = rotation.videoRotationAngleForHorizonLevelCapture
            if connection.isVideoRotationAngleSupported(angle) { connection.videoRotationAngle = angle }
            let settings = AVCapturePhotoSettings()
            settings.maxPhotoDimensions = output.maxPhotoDimensions
            output.capturePhoto(with: settings, delegate: self)
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        let data = error == nil ? photo.fileDataRepresentation() : nil
        queue.async { [self] in
            guard let data, let image = CIImage(data: data, options: [.applyOrientationProperty: true]) else {
                finish(nil)
                return
            }
            finish(CIContext().createCGImage(image, from: image.extent))
        }
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishCaptureFor resolvedSettings: AVCaptureResolvedPhotoSettings,
                     error: Error?) {
        if error != nil { queue.async { [self] in finish(nil) } }
    }

    private func finish(_ image: CGImage?) {
        guard let shutter else { return }
        self.shutter = nil
        Task { @MainActor in shutter(image) }
    }

    struct Preview: UIViewRepresentable {
        let camera: CameraCapture

        func makeUIView(context: Context) -> Finder {
            let view = Finder()
            view.preview.session = camera.session
            view.preview.videoGravity = .resizeAspectFill
            return view
        }

        func updateUIView(_ view: Finder, context: Context) { view.setNeedsLayout() }

        static func dismantleUIView(_ view: Finder, coordinator: ()) { view.preview.session = nil }
    }

    final class Finder: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var preview: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }

        override func layoutSubviews() {
            super.layoutSubviews()
            guard let connection = preview.connection else { return }
            let angle: CGFloat
            switch window?.windowScene?.interfaceOrientation {
            case .landscapeLeft: angle = 0
            case .landscapeRight: angle = 180
            case .portraitUpsideDown: angle = 270
            default: angle = 90
            }
            if connection.isVideoRotationAngleSupported(angle) { connection.videoRotationAngle = angle }
        }
    }
}
