#!/usr/bin/env swift
import Foundation
import AVFoundation
import Vision

struct Args {
    var videoPath: String
    var fps: Double = 1.0
    var upperBodyOnly: Bool = false
}

func usage() -> Never {
    FileHandle.standardError.write(Data("usage: count_people.swift <video> [--fps N] [--upper-body-only]\n".utf8))
    exit(2)
}

func die(_ message: String, code: Int32 = 1) -> Never {
    FileHandle.standardError.write(Data("\(message)\n".utf8))
    exit(code)
}

func parseArgs() -> Args {
    let argv = CommandLine.arguments
    guard argv.count >= 2 else { usage() }
    if argv[1] == "-h" || argv[1] == "--help" { usage() }
    var args = Args(videoPath: argv[1])
    var i = 2
    while i < argv.count {
        switch argv[i] {
        case "--fps":
            guard i + 1 < argv.count, let v = Double(argv[i + 1]), v > 0 else { usage() }
            args.fps = v
            i += 2
        case "--upper-body-only":
            args.upperBodyOnly = true
            i += 1
        case "-h", "--help":
            usage()
        default:
            FileHandle.standardError.write(Data("unknown argument: \(argv[i])\n".utf8))
            usage()
        }
    }
    return args
}

let args = parseArgs()
let url = URL(fileURLWithPath: args.videoPath)
guard FileManager.default.fileExists(atPath: url.path) else {
    die("file not found: \(args.videoPath)")
}

let asset = AVURLAsset(url: url)

let duration: CMTime
do {
    duration = try await asset.load(.duration)
} catch {
    die("failed to load asset: \(error)")
}

let totalSeconds = CMTimeGetSeconds(duration)
guard totalSeconds.isFinite, totalSeconds > 0 else {
    die("invalid duration")
}

let generator = AVAssetImageGenerator(asset: asset)
generator.appliesPreferredTrackTransform = true
generator.requestedTimeToleranceBefore = .zero
generator.requestedTimeToleranceAfter = .zero

let step = 1.0 / args.fps
var t = 0.0
var maxCount = 0
var maxAtTime: Double = 0
var sampled = 0

while t < totalSeconds {
    let cmTime = CMTime(seconds: t, preferredTimescale: 600)
    let cgImage: CGImage
    do {
        cgImage = try await generator.image(at: cmTime).image
    } catch {
        t += step
        continue
    }

    let request = VNDetectHumanRectanglesRequest()
    request.upperBodyOnly = args.upperBodyOnly

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([request])
        let count = request.results?.count ?? 0
        if count > maxCount {
            maxCount = count
            maxAtTime = t
        }
        sampled += 1
    } catch {
        FileHandle.standardError.write(Data("vision error at \(t)s: \(error)\n".utf8))
    }

    t += step
}

let result: [String: Any] = [
    "source": args.videoPath,
    "max_count": maxCount,
    "at_frame_time_seconds": maxAtTime,
    "sampled_frames": sampled,
    "sample_fps": args.fps,
    "video_duration_seconds": totalSeconds
]

let data = try JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys])
FileHandle.standardOutput.write(data)
FileHandle.standardOutput.write(Data("\n".utf8))
