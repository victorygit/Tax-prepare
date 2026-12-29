(() => {
  const picker = document.createElement("input");
  picker.type = "file";
  picker.accept = ".csv,text/csv";
  picker.hidden = true;
  document.body.append(picker);

  picker.addEventListener(
    "change",
    async () => {
      picker.remove();
      const file = picker.files?.[0];
      if (!file) {
        console.info("No invoice list selected.");
        return;
      }

      const orderLinks = new Map();
      const lines = (await file.text()).split(/\r?\n/);
      for (const rawLine of lines) {
        const line = rawLine.trim().replace(/^"|"$/g, "");
        if (!/^https:\/\/www\.amazon\.ca\/your-orders\/invoice\/popover\?/i.test(line)) {
          continue;
        }

        const url = new URL(line);
        const orderId = url.searchParams.get("orderId");
        if (orderId && !orderLinks.has(orderId)) {
          orderLinks.set(orderId, url.href);
        }
      }

      if (orderLinks.size === 0) {
        throw new Error("The selected file contains no Amazon invoice links.");
      }

      const results = [];
      for (const [orderId, invoicePageUrl] of orderLinks) {
        try {
          const pageResponse = await fetch(invoicePageUrl, {
            credentials: "include",
          });
          if (!pageResponse.ok) {
            throw new Error(`Invoice page returned HTTP ${pageResponse.status}`);
          }

          const pageHtml = await pageResponse.text();
          const pageDocument = new DOMParser().parseFromString(
            pageHtml,
            "text/html",
          );
          const invoiceLink = [...pageDocument.querySelectorAll("a[href]")].find(
            (anchor) =>
              /\binvoice\b/i.test(anchor.textContent) &&
              /\/documents\/download\/[^/]+\/invoice\.pdf/i.test(anchor.href),
          );
          if (!invoiceLink) {
            throw new Error("No invoice PDF link on this order.");
          }

          const pdfResponse = await fetch(invoiceLink.href, {
            credentials: "include",
          });
          if (!pdfResponse.ok) {
            throw new Error(`Invoice PDF returned HTTP ${pdfResponse.status}`);
          }

          const pdf = await pdfResponse.blob();
          if (
            !pdf.type.toLowerCase().includes("application/pdf") &&
            !(await pdf.slice(0, 5).text()).startsWith("%PDF-")
          ) {
            throw new Error("The invoice response was not a PDF.");
          }

          const objectUrl = URL.createObjectURL(pdf);
          const download = document.createElement("a");
          download.href = objectUrl;
          download.download = `Amazon Invoice - ${orderId}.pdf`;
          document.body.append(download);
          download.click();
          download.remove();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);

          results.push({ orderId, status: "downloaded" });
        } catch (error) {
          results.push({
            orderId,
            status: "failed",
            error: error instanceof Error ? error.message : String(error),
          });
        }

        await new Promise((resolve) => setTimeout(resolve, 500));
      }

      console.table(results);
      console.info(
        `Finished ${orderLinks.size} unique orders; ` +
          `${results.filter((result) => result.status === "downloaded").length} PDFs downloaded.`,
      );
    },
    { once: true },
  );

  picker.click();
})();
