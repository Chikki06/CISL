let printer = null;

function getZPL(code) {
    let qr_data = 'https://cisl-inference.beckman.illnois.edu/QRlink/' + code
    let inst = code.substring(0, 2);
    let code_end = code.substring(2);
    return `^XA
    ^PW266
    ^LL266
    ^LH20,25
    ^FO6,1
    ^BQN,2,3,Q,7
    ^FDM,${qr_data}^FS
    ^FO108,12
    ^A0N,36,36
    ^FB600,1,0,L,0
    ^FD${inst}^FS
    ^FO108,48
    ^A0N,36,36
    ^FB600,1,0,L,0
    ^FD${code_end}^FS
^XZ`;
}

function printBarcodes(encoded) {
    // If encoded is provided, decode codes from it
    let codes = [];
    if (encoded) {
        try {
            codes = JSON.parse(atob(encoded.replace(/-/g, '+').replace(/_/g, '/')));
        } catch (e) {
            alert("Failed to decode QR codes for printing.");
            return;
        }
    } else {
        codes = Array.from(document.querySelectorAll('#barcode-list li')).map(el => el.innerText);
    }

    // First check if BrowserPrint is available
    if (typeof BrowserPrint === 'undefined') {
        alert("Zebra Browser Print is not loaded. Please install and run Zebra Browser Print software.");
        return;
    }

    if (!printer) {
        // Get available devices first
        BrowserPrint.getLocalDevices(
            function(devices) {
                console.log("Available devices:", devices);
                
                // Extract printer array from devices object
                const printers = devices.printer || [];
                console.log("Available printers:", printers);
                
                if (printers.length > 0) {
                    // Use the first available printer
                    printer = printers[0];
                    console.log("Selected printer:", printer);
                    sendPrints(codes);
                } else {
                    // Fallback to getDefaultDevice
                    BrowserPrint.getDefaultDevice("printer", function(p) {
                        if (p && p.name) {
                            printer = p;
                            console.log("Default printer found:", printer);
                            sendPrints(codes);
                        } else {
                            alert("No valid Zebra printer found. Please check your printer connection.");
                        }
                    }, function(error) {
                        alert("No Zebra printer found. Please install and run Zebra Browser Print.");
                        console.error("Printer error:", error);
                    });
                }
            },
            function(error) {
                console.error("Error getting devices:", error);
                alert("Error connecting to Zebra Browser Print service.");
            }
        );
    } else {
        sendPrints(codes);
    }

    function afterPrintAll() {
        if (encoded) {
            // POST to server to add to DB
            fetch(`/print-qr/${encoded}`, {method: "POST"})
                .then(res => res.json())
                .then(data => {
                    if (data.success) {
                        alert("All QR codes printed and added to database!");
                    } else {
                        alert("Printed, but failed to add to database.");
                    }
                })
                .catch(() => alert("Error adding printed QR codes to database."));
        }
    }

    let printedCount = 0;
    function sendPrints(codes) {
        if (!printer) {
            alert("Printer is not initialized.");
            return;
        }

        // Validate printer has required properties
        if (!printer.name && !printer.uid) {
            alert("Printer configuration is invalid. Please reconnect your printer.");
            console.error("Printer missing name/uid:", printer);
            return;
        }

        console.log("Sending to printer:", printer.name || printer.uid);
        
        codes.forEach((code, index) => {
            let zpl = getZPL(code);
            
            // Add a small delay between prints to avoid overwhelming the printer
            setTimeout(() => {
                printer.send(zpl, 
                    () => {
                        printedCount++;
                        if (printedCount === codes.length) afterPrintAll();
                    },
                    error => {
                        alert(`Failed to print code ${code}: ${error}`);
                    }
                );
            }, index * 100); // 100ms delay between each print
        });
    }
}

// Optional: Add a function to test printer connectivity
function testPrinter() {
    if (!printer) {
        alert("Please initialize printer first by clicking 'Print All Barcodes'");
        return;
    }
    
    const testZpl = "^XA^FO20,20^A0N,25,25^FDTest Print^FS^XZ";
    printer.send(testZpl,
        () => alert("Test print successful!"),
        error => {
            console.error("Test print failed:", error);
            alert(`Test print failed: ${error}`);
        }
    );
}