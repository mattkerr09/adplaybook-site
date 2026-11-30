import { start } from './serve.mjs';

export default async function globalSetup() {
  const server = await start(0);
  process.env.ADPLAYBOOK_E2E_URL = server.url;
  return server.close;
}
