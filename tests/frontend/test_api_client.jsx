import { test, expect } from "@vitest/unit";
import { describe } from "vitest";
import fetch from "node-fetch";

// Mock fetch globally for these tests
global.fetch = jest.fn();

describe("Frontend API Client Contract", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  describe("getHealth", () => {
    test("calls /health and returns status ok", async () => {
      const mockResponse = {
        ok: true,
        json: async () => ({ status: "ok", version: "0.1.0" }),
        headers: new Map([["X-Request-ID", "test-uuid"]]),
      };
      fetch.mockResolvedValue(mockResponse);

      const client = await import("../src/api/client");
      const result = await client.getHealth();
      expect(result.status).toBe("ok");
      expect(result.request_id).toBe("test-uuid");
    });

    test("normalizes error envelope", async () => {
      const mockResponse = {
        ok: false,
        status: 500,
        json: async () => ({
          error: "Internal error",
          code: "INTERNAL_ERROR",
          detail: "Something broke",
          request_id: "req-123",
        }),
        headers: new Map(),
      };
      fetch.mockResolvedValue(mockResponse);

      const client = await import("../src/api/client");
      const result = await client.getHealth();
      expect(result.error).toBe("Internal error");
      expect(result.code).toBe("INTERNAL_ERROR");
      expect(result.detail).toBe("Something broke");
      expect(result.request_id).toBe("req-123");
    });
  });

  describe("askQuestion", () => {
    test("sends question and receives no_context response", async () => {
      const mockResponse = {
        ok: true,
        json: async () => ({
          answer: "I don't know",
          status: "no_context",
          sources: [],
        }),
        headers: new Map(),
      };
      fetch.mockResolvedValue(mockResponse);

      const client = await import("../src/api/client");
      const result = await client.askQuestion("What is the meaning of life?");
      expect(result.status).toBe("no_context");
      expect(result.answer).toBe("I don't know");
      expect(result.sources).toEqual([]);
    });
  });

  describe("uploadDocument", () => {
    test("sends multipart FormData with file field", async () => {
      const formData = new FormData();
      formData.append("file", new Blob(["%PDF-1a"], { type: "application/pdf" }), "test.pdf");

      const mockResponse = {
        ok: true,
        json: async () => ({
          status: "501",
          document_id: "doc-1",
          filename: "test.pdf",
        }),
        headers: new Map(),
      };
      fetch.mockResolvedValue(mockResponse);

      const client = await import("../src/api/client");
      const result = await client.uploadDocument(formData);
      expect(result.status).toBe("501");
      expect(result.document_id).toBe("doc-1");
    });

    test("normalizes ApiError from upload response", async () => {
      const mockResponse = {
        ok: false,
        status: 415,
        json: async () => ({
          error: "Unsupported media type",
          code: "UNSUPPORTED_MEDIA_TYPE",
          detail: "Expected application/pdf",
          request_id: "req-456",
        }),
        headers: new Map(),
      };
      fetch.mockResolvedValue(mockResponse);

      const client = await import("../src/api/client");
      const result = await client.uploadDocument(new FormData());
      expect(result.error).toBe("Unsupported media type");
      expect(result.code).toBe("UNSUPPORTED_MEDIA_TYPE");
      expect(result.detail).toBe("Expected application/pdf");
      expect(result.request_id).toBe("req-456");
    });
  });
});
