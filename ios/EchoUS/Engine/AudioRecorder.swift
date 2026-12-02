import AVFoundation
import Foundation

final class AudioRecorder: NSObject, ObservableObject {
    @Published var isRecording: Bool = false
    @Published var lastRecordingURL: URL?

    private var recorder: AVAudioRecorder?

    func startRecording() throws {
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.playAndRecord, mode: .measurement, options: [.defaultToSpeaker])
        try session.setActive(true)

        let tmpURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("echous_\(UUID().uuidString.prefix(8)).wav")

        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatLinearPCM),
            AVSampleRateKey: 16000.0,
            AVNumberOfChannelsKey: 1,
            AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsBigEndianKey: false,
            AVLinearPCMIsFloatKey: false,
        ]

        let rec = try AVAudioRecorder(url: tmpURL, settings: settings)
        rec.prepareToRecord()
        guard rec.record() else {
            throw NSError(domain: "AudioRecorder", code: 1, userInfo: [NSLocalizedDescriptionKey: "无法启动麦克风录音"])
        }
        self.recorder = rec
        self.lastRecordingURL = tmpURL
        DispatchQueue.main.async { self.isRecording = true }
    }

    func stopRecording() -> URL? {
        recorder?.stop()
        recorder = nil
        DispatchQueue.main.async { self.isRecording = false }
        return lastRecordingURL
    }

    /// Read 16kHz mono PCM WAV into Float32 samples normalized to [-1, 1].
    static func loadFloatSamples(from url: URL) throws -> [Float] {
        let file = try AVAudioFile(forReading: url)
        let frameCount = AVAudioFrameCount(file.length)
        guard let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16000, channels: 1, interleaved: false),
              let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frameCount) else {
            throw NSError(domain: "AudioRecorder", code: 2, userInfo: [NSLocalizedDescriptionKey: "无法创建音频缓冲区"])
        }
        try file.read(into: buffer)
        guard let channelData = buffer.floatChannelData?[0] else { return [] }
        return Array(UnsafeBufferPointer(start: channelData, count: Int(buffer.frameLength)))
    }
}
