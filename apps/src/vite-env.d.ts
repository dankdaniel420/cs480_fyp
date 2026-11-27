/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Gateway origin for the dev server proxy; unset in the container. */
  readonly VITE_API_URL?: string
  /** Bypass the gateway and call the judge service directly. */
  readonly VITE_JUDGE_API_URL?: string
  /** Bypass the gateway and call the data service directly. */
  readonly VITE_DATA_API_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
