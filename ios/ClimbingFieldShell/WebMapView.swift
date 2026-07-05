import SwiftUI
import UIKit
import WebKit

struct WebMapView: UIViewRepresentable {
    let pack: VerifiedPack
    let onFailure: @MainActor (String) -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(pack: pack)
    }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.setURLSchemeHandler(
            context.coordinator.schemeHandler,
            forURLScheme: OfflineSchemeHandler.scheme
        )
        if let packBridge = context.coordinator.packBridge {
            configuration.userContentController.add(
                packBridge,
                name: PackBridge.handlerName
            )
        }

        let metadata = [
            "basemapPath": pack.manifest.basemapPath,
            "basemapSha256": pack.manifest.basemapSha256,
        ]
        if let data = try? JSONSerialization.data(withJSONObject: metadata),
           let json = String(data: data, encoding: .utf8) {
            configuration.userContentController.addUserScript(
                WKUserScript(
                    source: "window.__DIERKES_PACK_METADATA__ = \(json);",
                    injectionTime: .atDocumentStart,
                    forMainFrameOnly: true
                )
            )
        }

        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.isOpaque = false
        webView.backgroundColor = UIColor(red: 0.91, green: 0.89, blue: 0.83, alpha: 1)
        webView.scrollView.isScrollEnabled = false
        webView.navigationDelegate = context.coordinator
        context.coordinator.packBridge?.webView = webView

        if let initializationError = context.coordinator.initializationError {
            Task { @MainActor in
                onFailure(initializationError.localizedDescription)
            }
            return webView
        }

        var components = URLComponents()
        components.scheme = OfflineSchemeHandler.scheme
        components.host = OfflineSchemeHandler.host
        components.path = "/" + pack.manifest.entryPath
        if let url = components.url {
            webView.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData))
        }
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {}

    static func dismantleUIView(_ webView: WKWebView, coordinator: Coordinator) {
        webView.stopLoading()
        if coordinator.packBridge != nil {
            webView.configuration.userContentController.removeScriptMessageHandler(
                forName: PackBridge.handlerName
            )
        }
        coordinator.packBridge?.webView = nil
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        let schemeHandler: OfflineSchemeHandler
        let packBridge: PackBridge?
        let initializationError: Error?

        init(pack: VerifiedPack) {
            schemeHandler = OfflineSchemeHandler(pack: pack)
            do {
                packBridge = try PackBridge(pack: pack)
                initializationError = nil
            } catch {
                packBridge = nil
                initializationError = error
            }
        }

        func webView(
            _ webView: WKWebView,
            decidePolicyFor navigationAction: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            guard let url = navigationAction.request.url else {
                decisionHandler(.cancel)
                return
            }
            if url.scheme == OfflineSchemeHandler.scheme || url.scheme == "about" {
                decisionHandler(.allow)
                return
            }
            if navigationAction.navigationType == .linkActivated,
               url.scheme == "https" || url.scheme == "http" {
                UIApplication.shared.open(url)
            }
            decisionHandler(.cancel)
        }
    }
}
