import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

test("Full Enterprise E2E: Register -> Project -> Upload -> Graph -> GraphRAG -> Viewer -> Findings -> PDF Report -> Logout", async ({
  page,
}) => {
  const unique = `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
  const email = `pw_e2e_${unique}@aegis-auditor.com`;
  const orgName = `Playwright Org ${unique}`;
  const consoleErrors: string[] = [];

  page.on("pageerror", (err) => consoleErrors.push(err.message));

  // 1. Register new enterprise account
  await page.goto("/register");
  await expect(page.getByRole("heading", { name: /Crear espacio empresarial/i })).toBeVisible();
  await page.locator("#reg-name").fill("Carlos Auditor E2E");
  await page.locator("#reg-org").fill(orgName);
  await page.locator("#reg-email").fill(email);
  await page.locator("#reg-password").fill("AegisStrong#2026");
  await page.getByRole("button", { name: /Crear cuenta y espacio de trabajo/i }).click();

  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("heading", { name: /Panel de Inteligencia Documental/i })).toBeVisible();

  // 2. Create project "Proyecto Vega"
  await page.getByRole("link", { name: "Proyectos" }).click();
  await expect(page).toHaveURL(/\/projects/);
  await page.getByRole("button", { name: /Nuevo proyecto/i }).click();
  await page.locator("#proj-name").fill("Proyecto Vega");
  await page.locator("#proj-code").fill(`PRJ-VEGA-${unique.slice(-4).toUpperCase()}`);
  await page.locator("#proj-desc").fill("Contratos de proveedores para verificación E2E");
  await page.getByRole("button", { name: "Crear proyecto" }).click();
  await expect(page.getByText("Proyecto Vega")).toBeVisible();

  // 3. Upload 2 contract documents and wait for live processing to complete
  await page.getByRole("link", { name: "Documentos" }).first().click();
  await expect(page).toHaveURL(/\/documents/);
  await expect(page.getByRole("button", { name: "Seleccionar archivos" })).toBeEnabled();

  const fixturesDir = path.resolve(__dirname, "fixtures");
  const fileInput = page.locator('input[type="file"]').first();
  await fileInput.setInputFiles([
    path.join(fixturesDir, "e2e_contrato_solaris.txt"),
    path.join(fixturesDir, "e2e_contrato_polaris.txt"),
  ]);

  await expect(page.getByText("e2e_contrato_solaris.txt").first()).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText("e2e_contrato_polaris.txt").first()).toBeVisible({ timeout: 25_000 });

  // Wait until both documents finish Celery + Ollama + Neo4j ingestion ("Procesado")
  await expect
    .poll(
      async () => {
        const refreshBtn = page.getByRole("button", { name: "Actualizar" });
        if (await refreshBtn.isVisible()) {
          await refreshBtn.click();
        }
        return await page.locator("tbody").getByText("Procesado", { exact: true }).count();
      },
      { timeout: 140_000, intervals: [4000, 5000] }
    )
    .toBeGreaterThanOrEqual(2);

  // 4. Explore Knowledge Graph in Cytoscape.js
  await page.getByRole("link", { name: "Explorador de grafos" }).click();
  await expect(page).toHaveURL(/\/graph/);
  await expect(page.locator("canvas").first()).toBeVisible();
  await expect(page.locator("span", { hasText: /^[1-9]\d*\s+nodos$/ }).first()).toBeVisible({
    timeout: 20_000,
  });

  // 5. Execute live Hybrid GraphRAG query, verify subgraph & open verified citation viewer
  await page.getByRole("link", { name: "Asistente GraphRAG" }).click();
  await expect(page).toHaveURL(/\/intelligence/);
  const composer = page.locator("textarea");
  await composer.fill(
    "¿Qué proveedores tienen cláusulas de penalización en el Proyecto Vega y en qué documentos aparecen?"
  );
  await page.getByRole("button", { name: "Enviar consulta" }).click();

  // Wait for verified citation badge and grounded answer
  await expect(page.getByText(/Verificado \(/i).first()).toBeVisible({ timeout: 60_000 });
  const openPageBtn = page.getByRole("button", { name: /Abrir pág\. 1/i }).first();
  await expect(openPageBtn).toBeVisible();
  await openPageBtn.click();

  // Confirm Document Viewer Modal opens with verified quote banner & extracted content
  await expect(page.getByText(/Cita verificada:/i)).toBeVisible();
  await expect(page.getByText(/Contenido extraído — Página 1/i)).toBeVisible();
  await page.getByRole("button", { name: "Cerrar", exact: true }).click();

  // 6. Run Inconsistency Detector in Findings & inspect Timeline
  await page.getByRole("link", { name: "Hallazgos" }).click();
  await expect(page).toHaveURL(/\/findings/);
  await page.getByRole("button", { name: /Detectar inconsistencias/i }).click();
  await expect(page.getByText(/Escaneo de inconsistencias completado/i)).toBeVisible({
    timeout: 25_000,
  });

  // 7. Request Asynchronous ReportLab PDF Report & verify real PDF download
  await page.getByRole("link", { name: "Informes" }).click();
  await expect(page).toHaveURL(/\/reports/);
  await page.getByRole("button", { name: /Generar informe PDF/i }).click();
  await expect(page.getByText(/Listo para descarga/i).first()).toBeVisible({ timeout: 45_000 });

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: /Descargar PDF/i }).first().click();
  const download = await downloadPromise;
  const dlPath = await download.path();
  expect(dlPath).toBeTruthy();
  const pdfHead = fs.readFileSync(dlPath!).subarray(0, 5).toString("ascii");
  expect(pdfHead).toBe("%PDF-");

  // 8. Logout cleanly
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(page).toHaveURL(/\/login/);

  expect(consoleErrors).toEqual([]);
});
