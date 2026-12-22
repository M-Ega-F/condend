"use client";

import { useEffect, useRef, useState } from "react";
import "swagger-ui-dist/swagger-ui.css";

export function Swagger() {
  const container = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    import("swagger-ui-dist/swagger-ui-bundle.js").then(({ default: bundle }) => {
      if (cancelled || !container.current) return;
      bundle({
        url: "/api-docs/openapi.json",
        domNode: container.current,
        presets: [bundle.presets.apis],
        persistAuthorization: false,
        validatorUrl: null,
        queryConfigEnabled: false,
      });
    }).catch(() => {
      if (!cancelled) setFailed(true);
    });
    return () => { cancelled = true; };
  }, []);

  return <>
    {failed && <p role="alert" className="p-4">
      Swagger gagal dimuat. Buka spesifikasi OpenAPI melalui tautan di atas.
    </p>}
    <div ref={container} id="swagger-ui" />
  </>;
}
