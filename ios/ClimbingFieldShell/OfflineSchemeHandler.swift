import Foundation
import WebKit

final class OfflineSchemeHandler: NSObject, WKURLSchemeHandler {
    static let scheme = "offline-map"
    static let host = "app"

    private let pack: VerifiedPack
    private let queue = DispatchQueue(label: "org.openbeta.offline.scheme", qos: .userInitiated)
    private let lock = NSLock()
    private var stoppedTasks = Set<ObjectIdentifier>()

    init(pack: VerifiedPack) {
        self.pack = pack
    }

    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        let identifier = ObjectIdentifier(urlSchemeTask as AnyObject)
        queue.async { [weak self] in
            guard let self, let url = urlSchemeTask.request.url else { return }
            do {
                guard url.scheme == Self.scheme, url.host == Self.host else {
                    throw PackError.invalidPath(url.absoluteString)
                }
                let logicalPath = String(url.path.drop(while: { $0 == "/" }))
                let fileURL = try self.pack.fileURL(for: logicalPath)
                let data = try Data(contentsOf: fileURL, options: .mappedIfSafe)
                let headers = [
                    "Content-Type": Self.mimeType(for: fileURL.pathExtension),
                    "Content-Length": String(data.count),
                    "Cache-Control": "no-store",
                ]
                guard let response = HTTPURLResponse(
                    url: url,
                    statusCode: 200,
                    httpVersion: "HTTP/1.1",
                    headerFields: headers
                ) else {
                    throw PackError.invalidPath(url.absoluteString)
                }
                DispatchQueue.main.async {
                    guard !self.takeStopped(identifier) else { return }
                    urlSchemeTask.didReceive(response)
                    urlSchemeTask.didReceive(data)
                    urlSchemeTask.didFinish()
                }
            } catch {
                DispatchQueue.main.async {
                    guard !self.takeStopped(identifier) else { return }
                    urlSchemeTask.didFailWithError(error)
                }
            }
        }
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {
        let identifier = ObjectIdentifier(urlSchemeTask as AnyObject)
        lock.lock()
        stoppedTasks.insert(identifier)
        lock.unlock()
    }

    private func takeStopped(_ identifier: ObjectIdentifier) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return stoppedTasks.remove(identifier) != nil
    }

    private static func mimeType(for extensionName: String) -> String {
        switch extensionName.lowercased() {
        case "html": return "text/html; charset=utf-8"
        case "css": return "text/css; charset=utf-8"
        case "js", "mjs": return "text/javascript; charset=utf-8"
        case "json": return "application/json; charset=utf-8"
        case "geojson": return "application/geo+json; charset=utf-8"
        case "pmtiles": return "application/octet-stream"
        default: return "application/octet-stream"
        }
    }
}
