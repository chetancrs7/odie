/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string | undefined
  readonly VITE_OIDC_ISSUER: string | undefined
  readonly VITE_OIDC_CLIENT_ID: string | undefined
  readonly VITE_OIDC_REDIRECT_URI: string | undefined
  readonly VITE_OIDC_POST_LOGOUT_REDIRECT_URI: string | undefined
  readonly VITE_OIDC_SCOPE: string | undefined
  readonly VITE_OIDC_AUDIENCE: string | undefined
  readonly VITE_APP_VERSION: string | undefined
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
