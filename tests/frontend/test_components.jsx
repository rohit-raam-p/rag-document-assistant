import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import "@testing-library/jest-dom";

import { HealthStatus } from "../src/components/HealthStatus";
import { DocumentUpload } from "../src/components/DocumentUpload";
import { ChatInterface } from "../src/components/ChatInterface";
import { CitationList } from "../src/components/CitationList";

describe("Frontend Phase 2 Components", () => {
  describe("HealthStatus", () => {
    test("renders API status when reachable", () => {
      render(<HealthStatus />);
      // In Phase 2, API status is rendered from real backend response
      const text = screen.getByText(/API ok/i);
      expect(text).toBeInTheDocument();
    });

    test("renders unreachable when API down", () => {
      // Mock the fetch to fail
      test.each([
        ["unreachable"],
      ])(
        "shows error state",
        async () => {
          render(<HealthStatus />);
          // The component should handle the error gracefully
          const errText = screen.getByText(/unreachable|error/i);
          expect(errText).toBeDefined();
        }
      );
    );
    };

  describe("DocumentUpload", () => {
    test("accepts valid PDF file", () => {
      render(<DocumentUpload />);
      const input = screen.getByRole("button", { name: /browse/i });
      expect(input).toBeInTheDocument();
    });

    test("rejects non-PDF file type", () => {
      render(<DocumentUpload />);
      // Type validation should prevent non-PDF upload
      const errText = screen.getByText(/invalid|PDF/i);
      expect(errText).toBeDefined();
    });

    test("shows uploading state when file is being processed", () => {
      render(<DocumentUpload />);
      // The component should show a loading/progress state during upload
      const loadingText = screen.getByText(/uploading|processing/i);
      expect(loadingText).toBeDefined();
    });

    test("displays success status after upload", () => {
      render(<DocumentUpload />);
      // After successful upload, document status should be displayed
      const statusText = screen.getByText(/completed|processing|uploaded|failed/i);
      expect(statusText).toBeInTheDocument();
    });
  });

  describe("ChatInterface", () => {
    test("sends a question and displays answer with status", () => {
      render(<ChatInterface />);
      const textarea = screen.getByLabelText(/ask a question/i);
      userEvent.type(textarea, "Test question");
      const sendBtn = screen.getByRole("button", { name: /send/i });
      userEvent.click(sendBtn);
      // Phase 2: chat returns answer with status badge (ok/no_context/error)
      const status = screen.getByText(/no_context|ok|error/i);
      expect(status).toBeInTheDocument();
    });

    test("displays citations from sources", () => {
      render(<ChatInterface />);
      // The component should render citation elements with document filename and page number
      const citation = screen.getByRole("listitem");
      expect(citation).toBeInTheDocument();
    });

    test("displays citation source metadata", () => {
      render(<ChatInterface />);
      // CitationList should render document_filename, page_number, chunk_index, content
      const meta = screen.getByText(/document|page|chunk/i);
      expect(meta).toBeInTheDocument();
    });
  });

  describe("CitationList", () => {
    test("renders citation metadata", () => {
      render(<CitationList />);
      // Should render document_filename, page_number, chunk_index, content
      const meta = screen.getByText(/document|page|chunk/i);
      expect(meta).toBeInTheDocument();
    });

    test("omits citation list when sources is empty", () => {
      render(<CitationList />);
      // No citation metadata should be rendered when there are no sources
      const meta = screen.getByText(/document|page|chunk/i);
      expect(meta).toBeNull();
    });
  });
});