document.addEventListener('DOMContentLoaded', function() {


    // Table resize functionality
    const createResizableTable = function(table) {
        const cols = table.querySelectorAll('th');
        [].forEach.call(cols, function(col) {
            // Add a resizer element to the column
            const resizer = document.createElement('div');
            resizer.classList.add('resizer');
            resizer.style.cssText = `
                position: absolute;
                right: 0;
                top: 0;
                height: 100%;
                width: 5px;
                background: rgba(0, 0, 0, 0.1);
                cursor: col-resize;
                user-select: none;
                touch-action: none;
            `;
            col.appendChild(resizer);
            createResizableColumn(col, resizer);
        });
    };

    const createResizableColumn = function(col, resizer) {
        let x = 0;
        let w = 0;

        const mouseDownHandler = function(e) {
            x = e.clientX;
            const styles = window.getComputedStyle(col);
            w = parseInt(styles.width, 10);
            
            document.addEventListener('mousemove', mouseMoveHandler);
            document.addEventListener('mouseup', mouseUpHandler);
            resizer.classList.add('resizing');
        };

        const mouseMoveHandler = function(e) {
            const dx = e.clientX - x;
            col.style.width = `${w + dx}px`;
        };

        const mouseUpHandler = function() {
            resizer.classList.remove('resizing');
            document.removeEventListener('mousemove', mouseMoveHandler);
            document.removeEventListener('mouseup', mouseUpHandler);
        };

        resizer.addEventListener('mousedown', mouseDownHandler);
    };

    // Add resizing styles
    const style = document.createElement('style');
    style.textContent = `
        .resizer {
            position: absolute;
            right: 0;
            top: 0;
            height: 100%;
            width: 5px;
            background: rgba(0, 0, 0, 0.1);
            cursor: col-resize;
            user-select: none;
            touch-action: none;
        }
        
        .resizer.resizing {
            background: rgba(0, 0, 0, 0.2);
        }
        
        th {
            position: relative;
        }
    `;
    document.head.appendChild(style);
    const table = document.getElementById('Tissue_data');
    const searchInput = document.getElementById('tableSearch');
    const columnToggles = document.getElementById('columnToggles');


    // Initialize column toggles with forced styling
    function initializeColumnToggles() {
        const headers = Array.from(table.querySelectorAll('th')).slice(0, -1);
        headers.forEach((header, index) => {
            const columnName = header.textContent.trim();
            if (columnName !== '') {
                const defaultVisible = ['ID', 'Sample ID', 'Image Type'].includes(columnName);
                const toggle = document.createElement('div');
                toggle.className = 'column-toggle';
                
                const input = document.createElement('input');
                input.type = 'checkbox';
                input.id = `toggle_${index}`;
                input.checked = defaultVisible;
                
                const label = document.createElement('label');
                label.className = 'column-toggle__label';
                label.htmlFor = `toggle_${index}`;
                label.textContent = columnName;
                
                toggle.appendChild(input);
                toggle.appendChild(label);
                columnToggles.appendChild(toggle);

                // Make the entire toggle clickable
                toggle.addEventListener('click', (e) => {
                    if (e.target === input) return; // Prevent double-toggle when clicking checkbox
                    input.checked = !input.checked;
                    const checked = input.checked;
                    const cells = table.querySelectorAll(`td:nth-child(${index + 1}), th:nth-child(${index + 1})`);
                    cells.forEach(cell => {
                        cell.style.display = checked ? '' : 'none';
                    });
                });

                // Add the original change event for the checkbox
                input.addEventListener('change', (e) => {
                    const checked = e.target.checked;
                    const cells = table.querySelectorAll(`td:nth-child(${index + 1}), th:nth-child(${index + 1})`);
                    cells.forEach(cell => {
                        cell.style.display = checked ? '' : 'none';
                    });
                });

                // Trigger initial visibility
                if (!defaultVisible) {
                    const cells = table.querySelectorAll(`td:nth-child(${index + 1}), th:nth-child(${index + 1})`);
                    cells.forEach(cell => {
                        cell.style.display = 'none';
                    });
                }
            }
        });
    }

    // Initialize sorting
    function initializeSorting() {
        const headers = table.querySelectorAll('th');
        headers.forEach((header, index) => {
            if (header.textContent.trim() !== '') {
                
                header.addEventListener('click', () => {
                    const isAsc = header.classList.contains('sorted-asc');
                    
                    // Remove sorting classes from all headers
                    headers.forEach(h => {
                        h.classList.remove('sorted-asc', 'sorted-desc');
                    });

                    // Add appropriate sorting class
                    header.classList.add(isAsc ? 'sorted-desc' : 'sorted-asc');

                    // Sort the table
                    const rows = Array.from(table.querySelectorAll('tbody tr'));
                    const sortedRows = rows.sort((a, b) => {
                        const aValue = a.cells[index].textContent.trim();
                        const bValue = b.cells[index].textContent.trim();
                        
                        if (!isNaN(aValue) && !isNaN(bValue)) {
                            return isAsc ? bValue - aValue : aValue - bValue;
                        }
                        return isAsc ? 
                            bValue.localeCompare(aValue) : 
                            aValue.localeCompare(bValue);
                    });

                    // Update table body
                    const tbody = table.querySelector('tbody');
                    sortedRows.forEach(row => tbody.appendChild(row));
                });
            }
        });
    }

    // Initialize search
    function initializeSearch() {
        
        searchInput.addEventListener('input', (e) => {
            filterTable();
        });
    }

    // Modified filter function
    function filterTable() {
        const searchTerm = searchInput.value.toLowerCase();
        const showOnlyAvailable = document.getElementById('toggle_available').checked;
        const rows = table.querySelectorAll('tbody tr');

        rows.forEach(row => {
            const text = Array.from(row.cells)
                .map(cell => cell.textContent.trim().toLowerCase())
                .join(' ');
            
            const sampleCell = row.querySelector('td:nth-child(3)'); // Sample ID column
            const isAvailable = sampleCell && sampleCell.querySelector('.sample-link');
            
            const matchesSearch = text.includes(searchTerm);
            const matchesAvailable = !showOnlyAvailable || isAvailable;
            
            row.style.display = (matchesSearch && matchesAvailable) ? '' : 'none';
        });
    }

    // Add event listener for available toggle and trigger initial filter
    const availableToggle = document.getElementById('toggle_available');
    const specialToggleContainer = availableToggle.closest('.special-toggle');
    
    if (specialToggleContainer) {
        specialToggleContainer.addEventListener('click', (e) => {
            availableToggle.checked = !availableToggle.checked;
            filterTable();
        });
        
        // Prevent double-toggling when clicking the checkbox directly
        availableToggle.addEventListener('click', (e) => {
            e.stopPropagation();
        });
        
        // Trigger initial filter after a short delay
        setTimeout(() => {
            filterTable();
        }, 100);
    }
    
    // Handle delete button clicks via AJAX
    function initializeDeleteButtons() {
        table.addEventListener('click', function(e) {
            if (e.target && e.target.classList.contains('delete-entry-btn')) {
                const btn = e.target;
                const uniqueId = btn.getAttribute('data-unique-id');
                const row = btn.closest('tr');
                if (confirm('Are you sure you want to delete this entry?')) {
                    fetch(`/delete/${uniqueId}`, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-Requested-With': 'XMLHttpRequest'
                        }
                    })
                    .then(response => {
                        if (response.ok) {
                            row.remove();
                        } else {
                            alert('Delete failed.');
                        }
                    })
                    .catch(() => alert('Delete failed.'));
                }
            }
        });
    }

    // Initialize all features
    initializeColumnToggles();
    initializeSorting();
    initializeSearch();
    initializeDeleteButtons();

    // Initialize resizable columns
    if (table) {
        createResizableTable(table);
    }
});

