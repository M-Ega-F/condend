declare module "swagger-ui-dist/swagger-ui-bundle.js" {
  const bundle: ((options: Record<string, unknown>) => unknown) & {
    presets: { apis: unknown };
  };
  export default bundle;
}
