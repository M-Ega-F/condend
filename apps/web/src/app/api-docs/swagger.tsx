"use client";

import Script from "next/script";

type SwaggerBundle = ((options: Record<string, unknown>) => unknown) & {
  presets: { apis: unknown };
};
export function Swagger() {
  return <>
    {/* Serve the installed distribution locally. */}
    {/* eslint-disable-next-line @next/next/no-css-tags */}
    <link rel="stylesheet" href="/api-docs/assets/swagger-ui.css" />
    <div id="swagger-ui" />
    <Script src="/api-docs/assets/swagger-ui-bundle.js" strategy="afterInteractive" onReady={() => {
      const bundle = (window as unknown as { SwaggerUIBundle: SwaggerBundle }).SwaggerUIBundle;
      bundle({ url: "/api-docs/openapi.json", dom_id: "#swagger-ui", presets: [bundle.presets.apis],
        persistAuthorization: false, validatorUrl: null, queryConfigEnabled: false });
    }} />
  </>;
}
