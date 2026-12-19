import { MAX_UPLOAD_BYTES, PDF_MIME_TYPE } from '../api/types.js';

/**
 * @param {File | null} file
 * @returns {string} validation message, or '' when the file is acceptable
 */
export function validatePdfFile(file) {
  if (!file) return 'Please choose a PDF file.';

  const nameLooksPdf = file.name.toLowerCase().endsWith('.pdf');
  const typeLooksPdf = file.type === PDF_MIME_TYPE;
  if (!nameLooksPdf || !typeLooksPdf) return 'Only PDF files are supported.';
  if (file.size === 0) return 'The selected file is empty.';
  if (file.size > MAX_UPLOAD_BYTES) {
    return `File is too large (max ${Math.round(MAX_UPLOAD_BYTES / (1024 * 1024))} MB).`;
  }
  return '';
}
