// Export the synthetic CSV as one import-compatible worksheet; no AI predictions.
import fs from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { Workbook, SpreadsheetFile } from '@oai/artifact-tool';

const data = fileURLToPath(new URL('../data/', import.meta.url));
const workbook = await Workbook.fromCSV(await fs.readFile(`${data}/sample_materials.csv`, 'utf8'), {
  sheetName: 'Synthetic materials',
});
const sheet = workbook.worksheets.getItemAt(0);
sheet.showGridLines = false;
sheet.getRange('A1:E101').format.font = { name: 'Arial', size: 10, color: '#172033' };
sheet.getRange('A1:E101').format.rowHeight = 30;
sheet.getRange('A1:E101').format.verticalAlignment = 'center';
sheet.getRange('A1:E1').format = {
  fill: '#243B53', font: { name: 'Arial', size: 10, bold: true, color: '#FFFFFF' },
};
sheet.getRange('A1:E1').format.horizontalAlignment = 'center';
sheet.getRange('A1:B101').format.columnWidth = 25;
// Values remain strings; the six-digit format also preserves preview padding.
sheet.getRange('B2:B101').setNumberFormat('000000');
sheet.getRange('C1:C101').format.columnWidth = 84;
sheet.getRange('C2:C101').format.wrapText = true;
sheet.getRange('D1:D101').format.columnWidth = 24;
sheet.getRange('E1:E101').format.columnWidth = 10;
sheet.freezePanes.freezeRows(1);
sheet.tables.add('A1:E101', true, 'SyntheticMaterials');
workbook.recalculate();
console.log((await workbook.inspect({ kind: 'table', range: "'Synthetic materials'!A1:E6", include: 'values', tableMaxRows: 6, tableMaxCols: 5, maxChars: 2200 })).ndjson);
const preview = await workbook.render({ sheetName: sheet.name, range: 'A1:E11', scale: 1.5, format: 'png' });
await fs.writeFile(`${data}/.sample_preview.png`, new Uint8Array(await preview.arrayBuffer()));
await (await SpreadsheetFile.exportXlsx(workbook)).save(`${data}/sample_materials.xlsx`);
console.log('Exported data/sample_materials.xlsx');
