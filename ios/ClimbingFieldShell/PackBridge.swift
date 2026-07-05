import Foundation
import WebKit

final class PackBridge: NSObject, WKScriptMessageHandler {
    static let handlerName = "packBridge"
    private static let maximumReadLength: UInt64 = 8 * 1024 * 1024

    private let pack: VerifiedPack
    private let basemapURL: URL
    private let basemapSize: UInt64
    private let queue = DispatchQueue(label: "org.openbeta.offline.pack-bridge", qos: .userInitiated)
    weak var webView: WKWebView?

    init(pack: VerifiedPack) throws {
        self.pack = pack
        basemapURL = try pack.fileURL(for: pack.manifest.basemapPath)
        let values = try basemapURL.resourceValues(forKeys: [.fileSizeKey])
        guard let fileSize = values.fileSize, fileSize > 0 else {
            throw PackError.invalidSize(pack.manifest.basemapPath)
        }
        basemapSize = UInt64(fileSize)
    }

    func userContentController(
        _ userContentController: WKUserContentController,
        didReceive message: WKScriptMessage
    ) {
        guard message.name == Self.handlerName,
              message.frameInfo.isMainFrame,
              let body = message.body as? [String: Any],
              body["type"] as? String == "readRange",
              let requestID = body["requestId"] as? String else {
            return
        }

        do {
            guard body["path"] as? String == "/" + pack.manifest.basemapPath else {
                throw PackError.invalidPath(body["path"] as? String ?? "")
            }
            guard let offset = Self.uint64(body["offset"]),
                  let length = Self.uint64(body["length"]),
                  length > 0,
                  length <= Self.maximumReadLength,
                  offset <= basemapSize,
                  length <= basemapSize - offset else {
                throw PackError.invalidRange
            }
            read(requestID: requestID, offset: offset, length: length)
        } catch {
            respond(requestID: requestID, data: nil, error: error.localizedDescription)
        }
    }

    private func read(requestID: String, offset: UInt64, length: UInt64) {
        queue.async { [weak self] in
            guard let self else { return }
            do {
                let handle = try FileHandle(forReadingFrom: self.basemapURL)
                defer { try? handle.close() }
                try handle.seek(toOffset: offset)
                guard let data = try handle.read(upToCount: Int(length)), data.count == Int(length) else {
                    throw PackError.invalidPMTiles
                }
                self.respond(requestID: requestID, data: data, error: nil)
            } catch {
                self.respond(requestID: requestID, data: nil, error: error.localizedDescription)
            }
        }
    }

    private func respond(requestID: String, data: Data?, error: String?) {
        let payload: [String: Any] = [
            "requestId": requestID,
            "data": data?.base64EncodedString() ?? NSNull(),
            "error": error ?? NSNull(),
        ]
        guard let encoded = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: encoded, encoding: .utf8) else { return }
        DispatchQueue.main.async { [weak self] in
            self?.webView?.evaluateJavaScript(
                "window.__DIERKES_NATIVE_RANGE_RESPONSE__(\(json));"
            )
        }
    }

    private static func uint64(_ value: Any?) -> UInt64? {
        guard let number = value as? NSNumber else { return nil }
        let double = number.doubleValue
        guard double.isFinite, double >= 0, double.rounded() == double,
              double <= Double(UInt64.max) else { return nil }
        return UInt64(double)
    }
}
