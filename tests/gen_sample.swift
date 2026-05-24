#!/usr/bin/env swift
import Foundation
import AVFoundation
import CoreVideo

let argv = CommandLine.arguments
guard argv.count == 2 else {
    FileHandle.standardError.write(Data("usage: gen_sample.swift <output.mp4>\n".utf8))
    exit(2)
}

let outputURL = URL(fileURLWithPath: argv[1])
try? FileManager.default.removeItem(at: outputURL)
try FileManager.default.createDirectory(
    at: outputURL.deletingLastPathComponent(),
    withIntermediateDirectories: true
)

let width = 320
let height = 240
let fps: Int32 = 30
let durationSeconds = 2
let frameCount = Int(fps) * durationSeconds

let writer = try AVAssetWriter(outputURL: outputURL, fileType: .mp4)
let settings: [String: Any] = [
    AVVideoCodecKey: AVVideoCodecType.h264,
    AVVideoWidthKey: width,
    AVVideoHeightKey: height,
]
let input = AVAssetWriterInput(mediaType: .video, outputSettings: settings)
input.expectsMediaDataInRealTime = false

let adaptor = AVAssetWriterInputPixelBufferAdaptor(
    assetWriterInput: input,
    sourcePixelBufferAttributes: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: width,
        kCVPixelBufferHeightKey as String: height,
    ]
)
writer.add(input)

guard writer.startWriting() else {
    FileHandle.standardError.write(Data("startWriting failed: \(writer.error?.localizedDescription ?? "?")\n".utf8))
    exit(1)
}
writer.startSession(atSourceTime: .zero)

func makeBlackBuffer() -> CVPixelBuffer? {
    var buf: CVPixelBuffer?
    let attrs: [String: Any] = [
        kCVPixelBufferCGImageCompatibilityKey as String: true,
        kCVPixelBufferCGBitmapContextCompatibilityKey as String: true,
    ]
    CVPixelBufferCreate(
        kCFAllocatorDefault, width, height,
        kCVPixelFormatType_32BGRA, attrs as CFDictionary, &buf
    )
    guard let b = buf else { return nil }
    CVPixelBufferLockBaseAddress(b, [])
    let base = CVPixelBufferGetBaseAddress(b)!
    let total = CVPixelBufferGetBytesPerRow(b) * height
    memset(base, 0, total)
    CVPixelBufferUnlockBaseAddress(b, [])
    return b
}

for i in 0..<frameCount {
    while !input.isReadyForMoreMediaData {
        Thread.sleep(forTimeInterval: 0.01)
    }
    guard let buf = makeBlackBuffer() else {
        FileHandle.standardError.write(Data("buffer alloc failed at frame \(i)\n".utf8))
        exit(1)
    }
    let time = CMTime(value: Int64(i), timescale: fps)
    if !adaptor.append(buf, withPresentationTime: time) {
        FileHandle.standardError.write(Data("append failed at frame \(i): \(writer.error?.localizedDescription ?? "?")\n".utf8))
        exit(1)
    }
}

input.markAsFinished()
let sema = DispatchSemaphore(value: 0)
writer.finishWriting { sema.signal() }
sema.wait()

guard writer.status == .completed else {
    FileHandle.standardError.write(Data("writer failed: \(writer.error?.localizedDescription ?? "?")\n".utf8))
    exit(1)
}
FileHandle.standardError.write(Data("wrote \(outputURL.path)\n".utf8))
