import assert from 'node:assert/strict';
import test from 'node:test';

import { validatePdfFile } from '../../frontend/src/components/documentUploadValidation.js';

test('accepts a non-empty PDF with the matching MIME type and extension', () => {
  assert.equal(
    validatePdfFile({ name: 'report.pdf', type: 'application/pdf', size: 12 }),
    '',
  );
});

test('rejects a PDF extension with a non-PDF MIME type', () => {
  assert.equal(
    validatePdfFile({ name: 'report.pdf', type: 'text/plain', size: 12 }),
    'Only PDF files are supported.',
  );
});

test('rejects a PDF MIME type with a non-PDF extension', () => {
  assert.equal(
    validatePdfFile({ name: 'report.txt', type: 'application/pdf', size: 12 }),
    'Only PDF files are supported.',
  );
});
