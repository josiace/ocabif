package fr.ocabif.app;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {

    public static final String URL_ACCUEIL = "https://ocabif.onrender.com/";
    private static final String HOTE_APPLI = "ocabif.onrender.com";
    private static final int REQUETE_FICHIER = 1001;

    private WebView webView;
    private ValueCallback<Uri[]> retourFichier;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        int nuit = Color.parseColor("#1b1f4a");
        getWindow().setStatusBarColor(nuit);
        getWindow().setNavigationBarColor(nuit);

        webView = new WebView(this);
        WebSettings reglages = webView.getSettings();
        reglages.setJavaScriptEnabled(true);
        reglages.setDomStorageEnabled(true);
        reglages.setDatabaseEnabled(true);
        reglages.setAllowFileAccess(false);
        reglages.setAllowContentAccess(false);
        reglages.setSupportZoom(false);
        reglages.setUseWideViewPort(true);
        reglages.setLoadWithOverviewMode(true);
        reglages.setMediaPlaybackRequiresUserGesture(false);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(webView, true);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView vue, WebResourceRequest requete) {
                Uri url = requete.getUrl();
                String scheme = url.getScheme();
                String hote = url.getHost();

                if ("http".equals(scheme) || "https".equals(scheme)) {
                    if (hote != null && (HOTE_APPLI.equals(hote) || hote.endsWith("." + HOTE_APPLI))) {
                        return false;
                    }
                    ouvrirExterne(url);
                    return true;
                }
                ouvrirExterne(url);
                return true;
            }

            @Override
            public void onReceivedError(WebView vue, WebResourceRequest requete, WebResourceError erreur) {
                if (requete.isForMainFrame()) {
                    vue.loadUrl("file:///android_asset/hors_ligne.html");
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView vue, ValueCallback<Uri[]> callback,
                                             FileChooserParams parametres) {
                if (retourFichier != null) {
                    retourFichier.onReceiveValue(null);
                }
                retourFichier = callback;
                try {
                    startActivityForResult(parametres.createIntent(), REQUETE_FICHIER);
                } catch (Exception e) {
                    retourFichier = null;
                    return false;
                }
                return true;
            }
        });

        setContentView(webView);
        if (savedInstanceState == null) {
            webView.loadUrl(URL_ACCUEIL);
        } else {
            webView.restoreState(savedInstanceState);
        }
    }

    private void ouvrirExterne(Uri url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, url));
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQUETE_FICHIER && retourFichier != null) {
            retourFichier.onReceiveValue(
                    WebChromeClient.FileChooserParams.parseResult(resultCode, data));
            retourFichier = null;
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onPause() {
        if (webView != null) {
            webView.onPause();
        }
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle etat) {
        super.onSaveInstanceState(etat);
        if (webView != null) {
            webView.saveState(etat);
        }
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
