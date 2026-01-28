let viewer;
let anno;
let currentTool = 'pan';
let currentColor = '#000000';
let currentWidth = 4;
let tagColorMap = [
    ['Cancer', '#ff0000'],
    ['Not Cancer', '#00ff00']
];
let recentColors = ['#fffb00', '#ff9300', '#00fdff'];
let selectedAnnotation = null;
let isEditingAnnotation = false;
let isGestureActive = false;
let isAnnotated = false;

let zoomDebounceTimeout;

const isMobile = /iPhone|iPad|Android/i.test(navigator.userAgent) || 
                    ('ontouchstart' in window) || 
                    (navigator.maxTouchPoints > 0);
const isIOS = /iPhone|iPad/i.test(navigator.userAgent);

const zoomDebounceDelay = 50; 

let zoomRedrawThreshold = 0.3; 
let lastZoomLevel = 1;
let zoomRedrawEnabled = true;
let pixelsPerMicron = 1 / 0.69;
let currentImage = null;

function initOpenSeadragon(imageId, subdir) {
    if (viewer) viewer.destroy();
    if (anno) anno.destroy();

    document.getElementById('viewer').classList.add('loading');

    viewer = OpenSeadragon({
        id: 'viewer',
        prefixUrl: "https://cdnjs.cloudflare.com/ajax/libs/openseadragon/4.1.0/images/",
        showNavigationControl: true,
        showNavigator: true,
        zoomPerScroll: 1.2,

        tileSources: `/dzi/${subdir}/${imageId}.dzi`,
        homeFillsViewer: true,
        autoResize: true,
        defaultZoomLevel: 0,
        minZoomLevel: isMobile ? 0.8 : 0.4,
        maxZoomPixelRatio: 2.0,
        visibilityRatio: 1.0,
        constrainDuringPan: true,
        imageLoaderLimit: isMobile ? 100 : 1000, 
        maxImageCacheCount: isMobile ? 60 : 1000,  
        springStiffness: 7,
        animationTime: isMobile ? 0.8 : 0.5, 
        loadTilesWithAjax: true,
        ajaxHeaders: {
            'Cache-Control': 'max-age=3600',
            'Pragma': 'cache'
        },
        retryCount: 2,
        gestureSettingsMouse: {
            clickToZoom: false,
            dblClickToZoom: true,
            pinchToZoom: true,
            flickEnabled: !isMobile, 
            scrollToZoom: !isMobile
        },
        gestureSettingsTouch: {
            pinchToZoom: true,
            flickEnabled: false, 
            tapToZoom: false,
            dblTapToZoom: true,
            pinchRotate: false,
            scrollToZoom: false
        },
        placeholderFillStyle: '#F6F6F6',
        iOSDevice: isIOS
    });

    window.requestIdleCallback = window.requestIdleCallback || requestIdleCallbackPolyfill;

    let openTimeout;
    viewer.addHandler('open', function() {
        clearTimeout(openTimeout);
        openTimeout = setTimeout(() => {
            console.log('OpenSeadragon viewer opened');
            document.getElementById('viewer').classList.remove('loading');
            viewer.viewport.goHome(false); 

            requestIdleCallback(() => {
                createScaleBar();
                initAnnotorious();
            });
        }, 50);
    });

    viewer.addHandler('zoom', (event) => {
        handleZoomChange(event); 
    });

    viewer.addHandler('zoom-start', () => {
        isGestureActive = true;
        zoomRedrawEnabled = false;
    });

    viewer.addHandler('zoom-end', () => {
        isGestureActive = false;
    });

    viewer.addHandler('animation-finish', function(event) {
        if (zoomRedrawEnabled && anno && isAnnotated) {
            const currentZoom = viewer.viewport.getZoom();
            const zoomRatio = Math.abs(currentZoom - lastZoomLevel) / lastZoomLevel;

            if (zoomRatio >= zoomRedrawThreshold) {

                requestAnimationFrame(() => {
                    redrawAllAnnotations();
                    lastZoomLevel = currentZoom;
                });
            }
        }
    });

    viewer.addHandler('tile-load-failed', function(event) {
        const tile = event.tile;
        if (!tile._retryCount || tile._retryCount < 2) {
            tile._retryCount = (tile._retryCount || 0) + 1;
            tile.loaded = false;
            tile.exists = true;
            tile.image = null;

            setTimeout(() => {
                viewer.world.draw();
            }, 500 * tile._retryCount);
        }
    });

    viewer.addHandler('animation', updateScaleBar);
    viewer.addHandler('resize', updateScaleBar);
}

function initAnnotorious() {
    if (!viewer) return;

    try {
        anno = OpenSeadragon.Annotorious(viewer, {
            readOnly: false,
            disableEditor: false,
            drawOnSingleClick: false,
            allowEmpty: true,
            tools: [],
            widgets: [{
                widget: 'TAG',
                vocabulary: tagColorMap.map(([tag]) => tag)
            }]
        });

        anno.formatters = [getAnnotationFormatter()];

        if (window.Annotorious && window.Annotorious.SelectorPack) {
            Annotorious.SelectorPack(anno, {
                tools: ['freehand']
            });
        }

        setAnnotationTool('pan');
        initAnnotationEvents();
    } catch (error) {
        console.warn('Failed to initialize Annotorious:', error);

        setTimeout(() => {
            initAnnotorious();
        }, 1000);
    }
}

function initAnnotationEvents() {
    anno.on('createAnnotation', function(annotation) { 
        console.log('Created annotation:', annotation);
        isAnnotated = true;

        let style;
        const tagStyle = getTagStyle(annotation); 
        if (tagStyle) {
            style = {
                color: tagStyle.color,
                width: currentWidth 
            };
        } else {
            style = {
                color: currentColor, 
                width: currentWidth 
            };
        }
        annotation.style = style; 

        const colorHex = annotation.style.color.replace('#', '');
        const uniqueClass = `annotation-${colorHex}-${annotation.style.width}px`; 
        createAnnotationCSS(uniqueClass, annotation.style.color, annotation.style.width); 

        setTimeout(() => {
            const allAnnotations = anno.getAnnotations();
            const updatedAnnotation = allAnnotations.find(a => a.id === annotation.id);
            if (updatedAnnotation) {
                anno.removeAnnotation(updatedAnnotation);
                setTimeout(() => {
                    anno.addAnnotation(updatedAnnotation); 
                }, 10);
            }
        }, 50);
        setAnnotationTool('pan');
    });

    anno.on('updateAnnotation', function(annotation, previous) {
        console.log('Updated annotation:', annotation);
        if (!annotation.style && previous && previous.style) {
            annotation.style = previous.style;
        }
        selectedAnnotation = null;
        isEditingAnnotation = false;
    });

    anno.on('deleteAnnotation', function(annotation) {
        console.log('Deleted annotation:', annotation);
    });

    anno.on('selectAnnotation', function(annotation) {
        handleAnnotationSelection(annotation);
    });

    anno.on('cancelSelected', function(selection) {
        console.log('Cancelled/deselected annotation:', selection);
        selectedAnnotation = null;
        isEditingAnnotation = false;

        if (currentTool !== 'pan') {
            setTimeout(() => {
                restoreDrawingMode();
            }, 10);
        }
    });
}

function requestIdleCallbackPolyfill(callback, options = {}) {
    const timeout = options.timeout || 0;
    const startTime = performance.now();

    return setTimeout(() => {
        callback({
            didTimeout: false,
            timeRemaining() {
                return Math.max(0, 50 - (performance.now() - startTime));
            }
        });
    }, timeout);
}

function restoreDrawingMode() {
    if (!anno || currentTool === 'pan') return;

    try {
        anno.readOnly = false;
        anno.setDrawingEnabled(true);
        anno.setDrawingTool(currentTool);

        if (viewer) {
            viewer.setMouseNavEnabled(false);
        }

        console.log(`Restored drawing mode: ${currentTool}`);
    } catch (error) {
        console.warn(`Failed to restore drawing mode for tool ${currentTool}`, error);
    }
}

function getAnnotationFormatter() {
    return function(annotation) {

        if (annotation._isBeingFormatted) {
            return annotation._lastFormattedResult || {
                className: 'custom-annotation',
                'data-color': currentColor,
                'data-width': currentWidth
            };
        }

        annotation._isBeingFormatted = true;

        let style;

        const tagStyle = getTagStyle(annotation);

        let existingStyle = annotation.style || annotation.opts?.style || annotation.underlying?.style;

        if (tagStyle) {

            style = {
                color: tagStyle.color,
                width: existingStyle?.width || currentWidth
            };
        } else if (existingStyle) {

            style = {
                color: existingStyle.color || currentColor,
                width: existingStyle.width || currentWidth
            };
        } else {

            style = {
                color: currentColor,
                width: currentWidth
            };
        }

        annotation.style = style;

        updateTagColorMap(annotation, style.color);
        console.log('Formatting annotation with style - color:', style.color, 'width:', style.width);

        const colorHex = style.color.replace('#', '');
        const uniqueClass = `annotation-${colorHex}-${style.width}px`;
        createAnnotationCSS(uniqueClass, style.color, style.width);

        const result = {
            className: `custom-annotation ${uniqueClass}`,
            'data-color': style.color,
            'data-width': style.width
        };

        annotation._lastFormattedResult = result;
        annotation._isBeingFormatted = false;

        return result;
    };
}

function getZoomRedrawFormatter() {
    return function(annotation) {
        let style;

        const tagStyle = getTagStyle(annotation);

        let existingStyle = annotation.style || annotation.opts?.style || annotation.underlying?.style;

        if (tagStyle) {

            style = {
                color: tagStyle.color,
                width: existingStyle?.width || currentWidth
            };
        } else if (existingStyle) {

            style = {
                color: existingStyle.color || currentColor,
                width: existingStyle.width || currentWidth
            };
        } else {

            style = {
                color: currentColor,
                width: currentWidth
            };
        }

        annotation.style = style;

        const colorHex = style.color.replace('#', '');
        const uniqueClass = `annotation-${colorHex}-${style.width}px`;

        createAnnotationCSS(uniqueClass, style.color, style.width);

        return {
            className: `custom-annotation ${uniqueClass}`,
            'data-color': style.color,
            'data-width': style.width,
            'data-preserved-style': 'true'
        };
    };
}

function getTagStyle(annotation) {
    if (annotation.body && Array.isArray(annotation.body)) {
        const tag = annotation.body
            .filter(b => b.purpose === 'tagging')
            .map(b => b.value)[0];

        const tagEntry = tagColorMap.find(([t]) => t === tag);

        return tagEntry ? { color: tagEntry[1] } : null;
    }
    return null;
}

function updateTagColorMap(annotation, strokeColor) {
    if (annotation.body && Array.isArray(annotation.body)) {
        const tag = annotation.body.find(b => b.purpose === 'tagging')?.value;
        if (tag) {
            const existingTagEntry = tagColorMap.find(([t]) => t === tag);
            if (!existingTagEntry) {
                tagColorMap.push([tag, strokeColor]);
            }
        }
    }
}

const cssCreationCache = new Set();

function createAnnotationCSS(className, color, width) {
    const cacheKey = `${className}-${color}-${width}`;

    if (cssCreationCache.has(cacheKey)) {
        return;
    }

    if (document.querySelector(`style[data-class="${className}"]`)) {
        cssCreationCache.add(cacheKey);
        return;
    }

    const createStyle = () => {
        const styleElement = document.createElement('style');
        styleElement.setAttribute('data-class', className);
        styleElement.textContent = `
            .${className} .a9s-inner,
            .${className} path {
                stroke: ${color} !important;
                stroke-width: ${width}px !important;
                fill: transparent !important;
            }
            .${className}.a9s-annotation.editable:hover .a9s-inner,
            .${className}.a9s-annotation.editable:hover path {
                stroke: ${color} !important;
                stroke-width: ${width}px !important;
            }
            .${className} .a9s-handle {
                fill: #000000 !important;
                stroke: ${color} !important;
                stroke-width: 2px !important;
            }
        `;

        document.head.appendChild(styleElement);
        cssCreationCache.add(cacheKey);
    };

    requestIdleCallback(createStyle, { timeout: 100 });
}

function switchImage(imageId, image_type) {
    if (imageId) {

        currentImage = { name: imageId, image_type: image_type };

        updateImageHighlights();

        // Update the sample name display
        const sampleNameElement = document.getElementById('sampleName');
        if (sampleNameElement) {
            sampleNameElement.textContent = `${imageId} (${image_type})`;
        }

        showViewer();

        initOpenSeadragon(imageId, image_type);
        loadImageMetadata(imageId);
        setTimeout(() => {
            createFloatingControls();
            loadAnnotationsFromServer(imageId, image_type);
        }, 100); 
    }
}

function updateImageHighlights() {
    document.querySelectorAll('.image-item, .homepage-image-item').forEach(item => {
        item.classList.remove('selected', 'current-image');
    });

    if (currentImage) {
        const sidebarItems = document.querySelectorAll(
            `.image-item[data-image-name="${currentImage.name}"][data-image-type="${currentImage.image_type}"]`
        );
        sidebarItems.forEach(item => {
            item.classList.add('selected', 'current-image');
        });

        const homepageItems = document.querySelectorAll(
            `.homepage-image-item[data-image-name="${currentImage.name}"][data-image-type="${currentImage.image_type}"]`
        );
        homepageItems.forEach(item => {
            item.classList.add('current-image');
        });
    }
}
let currentPage = 1;
let imagesPerPage = 12; 
let allImages = []; 
let filteredImages = []; // Add this to track filtered results
let searchQuery = '';

// Filter by image type - default selections are IR and IR+VIS
let availableImageTypes = [];
let selectedImageTypes = ['IR', 'IR+VIS'];

function loadAvailableImages() {
    const imageList = document.getElementById('imageList');
    const imageGrid = document.getElementById('homepageImageGrid');

    if (imageList) {
        imageList.innerHTML = '<div class="homepage-loading"><div class="loading-circle"></div><div>Loading images...</div></div>';
    }
    if (imageGrid) {
        imageGrid.innerHTML = '<div class="homepage-loading"><div class="loading-circle"></div><div>Loading images...</div></div>';
    }

    fetch('/api/available-images', {
        headers: {
            'Cache-Control': 'max-age=3600',
            'Pragma': 'cache'
        }
    })
    .then(response => {
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        return response.json();
    })
    .then(data => {
        allImages = data;

        // Get parameters from URL
        const urlParams = new URLSearchParams(window.location.search);
        const pageParam = urlParams.get('page');
        const searchParam = urlParams.get('search');
        
        if (pageParam) {
            currentPage = parseInt(pageParam);
        }
        
        if (searchParam) {
            searchQuery = searchParam;
            // Update search input if it exists
            const searchInput = document.getElementById('viewerSearch');
            if (searchInput) {
                searchInput.value = searchQuery;
            }
        }

        // Apply search filter
        applySearchFilter();

        if (currentImage) {
            const imageIndex = filteredImages.findIndex(img => 
                img.name === currentImage.name && img.image_type === currentImage.image_type
            );

            if (imageIndex !== -1) {
                // Calculate the page where this image should be
                currentPage = Math.floor(imageIndex / imagesPerPage) + 1;
            }
        }

        updateImageList(filteredImages);
    })
    .catch(error => {
        console.error('Error fetching available images:', error);
        if (imageList) {
            imageList.innerHTML = '<div class="image-error">Failed to load images. Please try again.</div>';
        }
        if (imageGrid) {
            imageGrid.innerHTML = '<div class="homepage-loading">Failed to load images. Please try again.</div>';
        }
    });
}

function applySearchFilter() {
    // Start with all images
    let result = [...allImages];
    
    // Apply image type filter
    if (selectedImageTypes.length > 0 && selectedImageTypes.length < availableImageTypes.length) {
        result = result.filter(img => selectedImageTypes.includes(img.image_type));
    }
    
    // Apply search query filter
    if (searchQuery !== '') {
        result = result.filter(img =>
            img.name.toLowerCase().includes(searchQuery.toLowerCase())
        );
    }
    
    filteredImages = result;
    
    // Reset to page 1 when filters change
    const totalPages = Math.max(1, Math.ceil(filteredImages.length / imagesPerPage));
    if (currentPage > totalPages) {
        currentPage = 1;
    }
}

function handleSearchInput(e) {
    const newSearchQuery = e.target.value.trim();
    
    // Only update if search query actually changed
    if (newSearchQuery === searchQuery) return;
    
    searchQuery = newSearchQuery;
    currentPage = 1; // Reset to first page on new search

    // Update URL with search parameter
    updateURL();

    // Apply search filter
    applySearchFilter();

    // Update displays
    updateImageList(filteredImages, true);
    updateHomepageImageGrid(filteredImages, true);
}

// Image Type Filter Functions
function initImageTypeFilter() {
    const filterButton = document.getElementById('filterButton');
    const filterDropdown = document.getElementById('filterDropdown');
    const filterApply = document.getElementById('filterApply');
    const filterSelectAll = document.getElementById('filterSelectAll');
    
    if (!filterButton || !filterDropdown) return;
    
    // Load available image types from API
    loadImageTypes();
    
    // Toggle dropdown on button click
    filterButton.addEventListener('click', (e) => {
        e.stopPropagation();
        filterDropdown.classList.toggle('show');
        filterButton.classList.toggle('active');
    });
    
    // Close dropdown when clicking outside
    document.addEventListener('click', (e) => {
        if (!filterDropdown.contains(e.target) && e.target !== filterButton) {
            filterDropdown.classList.remove('show');
            filterButton.classList.remove('active');
        }
    });
    
    // Select All / Deselect All toggle
    filterSelectAll.addEventListener('click', () => {
        const checkboxes = document.querySelectorAll('#filterOptions input[type="checkbox"]');
        const allChecked = Array.from(checkboxes).every(cb => cb.checked);
        
        checkboxes.forEach(cb => {
            cb.checked = !allChecked;
        });
        
        filterSelectAll.textContent = allChecked ? 'Select All' : 'Deselect All';
    });
    
    // Apply filter on button click
    filterApply.addEventListener('click', () => {
        applyImageTypeFilter();
        filterDropdown.classList.remove('show');
        filterButton.classList.remove('active');
    });
}

function loadImageTypes() {
    fetch('/api/image-types')
        .then(response => response.json())
        .then(imageTypes => {
            availableImageTypes = imageTypes;
            
            // Set default selections: IR and IR+VIS if available
            const defaultTypes = ['IR', 'IR+VIS'];
            selectedImageTypes = defaultTypes.filter(type => availableImageTypes.includes(type));
            
            // If neither default type is available, select all
            if (selectedImageTypes.length === 0) {
                selectedImageTypes = [...availableImageTypes];
            }
            
            renderFilterOptions();
            updateFilterBadge();
        })
        .catch(error => {
            console.error('Error loading image types:', error);
        });
}

function renderFilterOptions() {
    const filterOptions = document.getElementById('filterOptions');
    if (!filterOptions) return;
    
    filterOptions.innerHTML = '';
    
    availableImageTypes.forEach(imageType => {
        const option = document.createElement('div');
        option.className = 'filter-option';
        
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.id = `filter-${imageType}`;
        checkbox.value = imageType;
        checkbox.checked = selectedImageTypes.includes(imageType);
        
        const label = document.createElement('label');
        label.htmlFor = `filter-${imageType}`;
        label.textContent = imageType;
        
        option.appendChild(checkbox);
        option.appendChild(label);
        filterOptions.appendChild(option);
        
        // Allow clicking on the option div to toggle checkbox
        option.addEventListener('click', (e) => {
            if (e.target !== checkbox) {
                checkbox.checked = !checkbox.checked;
            }
        });
    });
    
    updateSelectAllButton();
}

function updateSelectAllButton() {
    const filterSelectAll = document.getElementById('filterSelectAll');
    const checkboxes = document.querySelectorAll('#filterOptions input[type="checkbox"]');
    
    if (!filterSelectAll || checkboxes.length === 0) return;
    
    const allChecked = Array.from(checkboxes).every(cb => cb.checked);
    filterSelectAll.textContent = allChecked ? 'Deselect All' : 'Select All';
}

function applyImageTypeFilter() {
    const checkboxes = document.querySelectorAll('#filterOptions input[type="checkbox"]:checked');
    selectedImageTypes = Array.from(checkboxes).map(cb => cb.value);
    
    // If nothing selected, select all to show all images
    if (selectedImageTypes.length === 0) {
        selectedImageTypes = [...availableImageTypes];
        renderFilterOptions(); // Re-render to show all checked
    }
    
    currentPage = 1; // Reset to first page
    applySearchFilter();
    updateImageList(filteredImages, true);
    updateHomepageImageGrid(filteredImages, true);
    updateFilterBadge();
}

function updateFilterBadge() {
    const filterButton = document.getElementById('filterButton');
    if (!filterButton) return;
    
    // Remove existing badge
    const existingBadge = filterButton.querySelector('.filter-badge');
    if (existingBadge) {
        existingBadge.remove();
    }
    
    // Add badge if not all types are selected
    if (selectedImageTypes.length > 0 && selectedImageTypes.length < availableImageTypes.length) {
        const badge = document.createElement('span');
        badge.className = 'filter-badge';
        badge.textContent = selectedImageTypes.length;
        filterButton.appendChild(badge);
    }
}

function updateURL() {
    const urlParams = new URLSearchParams(window.location.search);
    
    // Handle search parameter
    if (searchQuery && searchQuery.length > 0) {
        urlParams.set('search', searchQuery);
    } else {
        urlParams.delete('search');
    }
    
    // Handle page parameter
    if (currentPage > 1) {
        urlParams.set('page', currentPage.toString());
    } else {
        urlParams.delete('page');
    }
    
    // Handle current image parameters (preserve if they exist)
    // This part remains the same as your existing code
    
    const newUrl = `${window.location.pathname}${urlParams.toString() ? '?' + urlParams.toString() : ''}`;
    window.history.pushState({}, '', newUrl);
}

function initSidebar() {
    const sidebarToggle = document.getElementById('sidebarToggle');
    const sidebarClose = document.getElementById('sidebarClose');
    const sidebarOverlay = document.getElementById('sidebarOverlay');

    sidebarToggle.addEventListener('click', toggleSidebar);
    sidebarClose.addEventListener('click', closeSidebar);
    sidebarOverlay.addEventListener('click', closeSidebar);

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeSidebar();
        }
        
        // Arrow key pagination for homepage
        const homepage = document.getElementById('homepage');
        const isHomepageActive = homepage && homepage.classList.contains('active');
        const isInputFocused = e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA';
        
        if (isHomepageActive && !isInputFocused) {
            const totalPages = Math.max(1, Math.ceil(filteredImages.length / imagesPerPage));
            
            if (e.key === 'ArrowLeft' && currentPage > 1) {
                e.preventDefault();
                goToPage(currentPage - 1);
            } else if (e.key === 'ArrowRight' && currentPage < totalPages) {
                e.preventDefault();
                goToPage(currentPage + 1);
            }
        }
    });
}

function toggleSidebar() {
    const sidebar = document.getElementById('imageSidebar');
    const toggle = document.getElementById('sidebarToggle');
    const overlay = document.getElementById('sidebarOverlay');

    if (sidebar.classList.contains('open')) {
        closeSidebar();
    } else {

        if (currentImage && filteredImages.length > 0) {
            const imageIndex = filteredImages.findIndex(img => 
                img.name === currentImage.name && img.image_type === currentImage.image_type
            );

            if (imageIndex !== -1) {
                const targetPage = Math.ceil((imageIndex + 1) / imagesPerPage);
                if (targetPage !== currentPage) {
                    currentPage = targetPage;
                }
            }
        }

        sidebar.classList.add('open');
        toggle.classList.add('active');
        overlay.classList.add('active');
        document.body.style.overflow = 'hidden'; 

        if (filteredImages.length > 0) {
            updateImageList(filteredImages);
        }
    }
}

function closeSidebar() {
    const sidebar = document.getElementById('imageSidebar');
    const toggle = document.getElementById('sidebarToggle');
    const overlay = document.getElementById('sidebarOverlay');

    sidebar.classList.remove('open');
    toggle.classList.remove('active');
    overlay.classList.remove('active');
    document.body.style.overflow = ''; 
}

function updateImageList(images, showLoading = false) {
    const imageList = document.getElementById('imageList');

    if (!imageList) return; 

    if (showLoading) {
        imageList.innerHTML = '<div class="homepage-loading"><div class="loading-circle"></div><div>Loading images...</div></div>';

        setTimeout(() => {
            updateImageList(images, false);
        }, 100);
        return;
    }

    // Handle empty search results
    if (images.length === 0) {
        if (searchQuery) {
            imageList.innerHTML = `
                <div class="no-results">
                    <div class="no-results-message">No images found for "${searchQuery}"</div>
                    <button onclick="clearSearch()" class="clear-search-btn">Clear Search</button>
                </div>
            `;
        } else {
            imageList.innerHTML = '<div class="no-results">No images available</div>';
        }
        return;
    }

    const totalPages = Math.max(1, Math.ceil(images.length / imagesPerPage));

    if (currentPage > totalPages) {
        currentPage = totalPages;
    }
    if (currentPage < 1) {
        currentPage = 1;
    }

    const startIndex = (currentPage - 1) * imagesPerPage;
    const endIndex = Math.min(startIndex + imagesPerPage, images.length);
    const currentPageImages = images.slice(startIndex, endIndex);

    imageList.innerHTML = '<div class="homepage-loading"><div class="loading-circle"></div><div>Loading images...</div></div>';

    preloadSidebarImages(currentPageImages).then((sidebarImageItems) => {

        imageList.innerHTML = '';

        sidebarImageItems.forEach(item => {
            imageList.appendChild(item);
        });

        const paginationContainer = document.createElement('div');
        paginationContainer.className = 'pagination-container sidebar-pagination-bottom';
        paginationContainer.innerHTML = createPaginationControls(images.length, true);
        imageList.appendChild(paginationContainer);

        setTimeout(() => {
            updateImageHighlights();
        }, 50);
    });
    updateHomepageImageGrid(images, showLoading);
}

function showHomepage() {
    const viewerView = document.getElementById('viewer');
    const viewerIsOpen = viewerView && viewerView.classList.contains('active');
    
    // Click 1: If viewer is open, close it and keep only search parameter
    if (viewerIsOpen) {
        currentImage = null;
        hideViewer();
        showHomeView();
        
        // Scroll to top when closing viewer
        window.scrollTo({
            top: 0,
            behavior: 'smooth'
        });
        
        // Keep only the search parameter if it exists
        const urlParams = new URLSearchParams(window.location.search);
        const searchParam = urlParams.get('search');
        
        if (searchParam) {
            window.history.pushState({}, '', `${window.location.pathname}?search=${searchParam}`);
        } else {
            window.history.pushState({}, '', window.location.pathname);
        }
        
        return; // Exit here - don't clear search yet!
    }
    
    // Click 2: We're on homepage view, check if there's a search parameter
    const urlParams = new URLSearchParams(window.location.search);
    const hasSearchParam = urlParams.has('search');
    
    if (hasSearchParam) {
        // Clear search and reset to clean homepage
        searchQuery = '';
        const searchInput = document.getElementById('viewerSearch');
        if (searchInput) {
            searchInput.value = '';
        }
        
        currentPage = 1;
        
        // Remove the search parameter from URL
        window.history.pushState({}, '', window.location.pathname);
        
        // Scroll to top
        window.scrollTo({
            top: 0,
            behavior: 'smooth'
        });
        
        // Apply filters and update display
        applySearchFilter();
        updateImageList(filteredImages, true);
        updateHomepageImageGrid(filteredImages, true);
    }
}

function preloadSidebarImages(images) {
    return new Promise((resolve) => {
        if (images.length === 0) {
            resolve([]);
            return;
        }

        const sidebarImageItems = [];
        let loadedCount = 0;
        const totalImages = images.length;

        const checkComplete = () => {
            loadedCount++;
            if (loadedCount >= totalImages) {
                resolve(sidebarImageItems);
            }
        };

        images.forEach((image, index) => {

            const imageItem = document.createElement('div');
            imageItem.className = 'image-item';
            imageItem.dataset.imageName = image.name;
            imageItem.dataset.imageType = image.image_type;
            imageItem.dataset.compoundId = image.compoundId;

            const { widthMM, heightMM } = getResolutionMM(image.resolution);

            const img = document.createElement('img');
            img.className = 'image-thumbnail';
            img.src = `/thumbnail/${image.image_type}/${image.name}`;
            img.alt = image.name;

            const onImageProcessed = () => {
                checkComplete();
            };

            img.onload = onImageProcessed;
            img.onerror = () => {
                img.style.display = 'none';
                onImageProcessed();
            };

            imageItem.innerHTML = `
                <div class="image-info">
                    <div class="image-name">${image.name}</div>
                    <div class="image-resolution">${image.resolution}</div>
                    <div class="image-model">
                    ${image.image_type}
                    </div>
                    <div class="image-mm">${widthMM} mm × ${heightMM} mm</div>
                </div>
            `;

            imageItem.insertBefore(img, imageItem.firstChild);

            imageItem.addEventListener('click', () => {
                selectImage(image.name, image.image_type);
                closeSidebar();
            });

            sidebarImageItems[index] = imageItem;
        });
    });
}

function createPaginationControls(totalImages, isSidebar = false) {
    const totalPages = Math.max(1, Math.ceil(totalImages / imagesPerPage));

    const safePage = Math.max(1, Math.min(currentPage, totalPages));

    const startImage = Math.min((safePage - 1) * imagesPerPage + 1, totalImages);
    const endImage = Math.min(safePage * imagesPerPage, totalImages);

    const pageNumbers = generatePageNumbers(safePage, totalPages);

    // Add search info to pagination if there's an active search
    const searchInfo = searchQuery ? ` (filtered by "${searchQuery}")` : '';

    return `
        <div class="pagination-controls ${isSidebar ? 'sidebar-pagination' : ''}">
            <div class="pagination-info">
                <span>Showing ${startImage}-${endImage} of ${totalImages} images${searchInfo}</span>
                <div class="images-per-page">
                    <label for="${isSidebar ? 'sidebar-' : ''}imagesPerPage">Per page:</label>
                    <select id="${isSidebar ? 'sidebar-' : ''}imagesPerPage" onchange="changeImagesPerPage(this.value, ${isSidebar})">
                        <option value="8" ${imagesPerPage === 8 ? 'selected' : ''}>8</option>
                        <option value="12" ${imagesPerPage === 12 ? 'selected' : ''}>12</option>
                        <option value="16" ${imagesPerPage === 16 ? 'selected' : ''}>16</option>
                        <option value="24" ${imagesPerPage === 24 ? 'selected' : ''}>24</option>
                        <option value="48" ${imagesPerPage === 48 ? 'selected' : ''}>48</option>
                        <option value="${totalImages}" ${imagesPerPage >= totalImages ? 'selected' : ''}>All</option>
                    </select>
                </div>
            </div>
            <div class="pagination-nav">
                <button onclick="goToPage(${safePage - 1})" ${safePage === 1 ? 'disabled' : ''} class="pagination-btn">
                    &lsaquo; Previous
                </button>

                ${pageNumbers.map(page => {
                    if (page === '...') {
                        return '<span class="pagination-ellipsis">...</span>';
                    } else {
                        return `<button onclick="goToPage(${page})" 
                                       class="pagination-btn page-number ${page === safePage ? 'active' : ''}" 
                                       ${page === safePage ? 'disabled' : ''}>
                                    ${page}
                                </button>`;
                    }
                }).join('')}

                <button onclick="goToPage(${safePage + 1})" ${safePage >= totalPages ? 'disabled' : ''} class="pagination-btn">
                    Next &rsaquo;
                </button>
            </div>
        </div>
    `;
}

function generatePageNumbers(current, total) {
    const pages = [];

    if (total <= 7) {

        for (let i = 1; i <= total; i++) {
            pages.push(i);
        }
    } else {

        pages.push(1);

        if (current > 4) {
            pages.push('...');
        }

        const start = Math.max(2, current - 1);
        const end = Math.min(total - 1, current + 1);

        for (let i = start; i <= end; i++) {
            if (i !== 1 && i !== total) {
                pages.push(i);
            }
        }

        if (current < total - 3) {
            pages.push('...');
        }

        if (total > 1) {
            pages.push(total);
        }
    }

    return pages;
}

let imageCache = new Map();

function updateHomepageImageGrid(images, showLoading = false) {
    const homepage = document.getElementById('homepage');

    if (!homepage) return; 

    if (showLoading) {
        homepage.innerHTML = `
            <div class="homepage-loading">
                <div class="loading-circle"></div>
                <div>Loading images...</div>
            </div>
        `;

        setTimeout(() => {
            updateHomepageImageGrid(images, false);
        }, 100);
        return;
    }

    // Handle empty search results
    if (images.length === 0) {
        if (searchQuery) {
            homepage.innerHTML = `
                <div class="no-results">
                    <div class="no-results-message">No images found for "${searchQuery}"</div>
                    <button onclick="clearSearch()" class="clear-search-btn">Clear Search</button>
                </div>
            `;
        } else {
            homepage.innerHTML = `
                <div class="homepage-loading">No images available</div>
            `;
        }
        return;
    }

    const totalPages = Math.max(1, Math.ceil(images.length / imagesPerPage));

    if (currentPage > totalPages) {
        currentPage = totalPages;
    }
    if (currentPage < 1) {
        currentPage = 1;
    }

    const startIndex = (currentPage - 1) * imagesPerPage;
    const endIndex = Math.min(startIndex + imagesPerPage, images.length);
    const currentPageImages = images.slice(startIndex, endIndex);

    preloadHomepageImages(currentPageImages).then((imageItems) => {

        homepage.innerHTML = `
            <div id="homepageImageGrid" class="image-grid"></div>
            <div class="homepage-pagination">
                ${createPaginationControls(images.length, false)}
            </div>
        `;

        const finalImageGrid = document.getElementById('homepageImageGrid');

        finalImageGrid.setAttribute('data-per-page', imagesPerPage);

        imageItems.forEach(item => {
            finalImageGrid.appendChild(item);
        });

        setTimeout(() => {
            updateImageHighlights();
        }, 50);

        if (homepage) {
            homepage.active = true;
        }
    });
}

function preloadHomepageImages(images) {
    return new Promise((resolve) => {
        if (images.length === 0) {
            resolve([]);
            return;
        }

        const imageItems = [];
        let loadedCount = 0;
        const totalImages = images.length;

        const checkComplete = () => {
            loadedCount++;
            if (loadedCount >= totalImages) {
                resolve(imageItems);
            }
        };

        images.forEach((image, index) => {
            const cacheKey = `${image.name}-${image.image_type}`;

            const imageItem = document.createElement('div');
            imageItem.className = 'homepage-image-item';
            imageItem.dataset.imageName = image.name;
            imageItem.dataset.imageType = image.image_type;

            const { widthMM, heightMM } = getResolutionMM(image.resolution);

            const img = document.createElement('img');
            img.className = 'homepage-thumbnail';
            img.src = `/thumbnail/${image.image_type}/${image.name}`;
            img.alt = image.name;

            const onImageProcessed = () => {
                checkComplete();
            };

            img.onload = onImageProcessed;
            img.onerror = () => {
                img.style.display = 'none';
                onImageProcessed();
            };

            imageItem.innerHTML = `
                <div class="homepage-image-info">
                    <div class="homepage-image-name">${image.name}</div>
                    <div class="homepage-image-resolution">${image.resolution}</div>
                    <div class="homepage-image-model">
                    ${image.image_type}
                    </div>
                    <div class="homepage-mm">${widthMM} mm × ${heightMM} mm</div>
                </div>
            `;

            imageItem.insertBefore(img, imageItem.firstChild);
            imageItem.addEventListener('click', () => {
                selectImage(image.name, image.image_type);
            });

            imageItems[index] = imageItem;
        });
    });
}

function goToPage(page) {
    const totalPages = Math.max(1, Math.ceil(filteredImages.length / imagesPerPage));
    if (page < 1 || page > totalPages) return;

    const pageChanged = page !== currentPage;
    currentPage = page;

    // Update URL with page and search parameters
    updateURL();

    if (pageChanged) {
        updateImageList(filteredImages, true);
        updateHomepageImageGrid(filteredImages, true);
    }
}

function changeImagesPerPage(newPerPage, isSidebar = false) {
    const oldPerPage = imagesPerPage;
    imagesPerPage = parseInt(newPerPage);
    if (imagesPerPage >= filteredImages.length) {
        imagesPerPage = filteredImages.length;
    }

    const currentStartImage = (currentPage - 1) * oldPerPage + 1;
    currentPage = Math.max(1, Math.ceil(currentStartImage / imagesPerPage));

    const mainSelect = document.getElementById('imagesPerPage');
    const sidebarSelect = document.getElementById('sidebar-imagesPerPage');

    if (mainSelect) {
        mainSelect.value = imagesPerPage.toString();
    }
    if (sidebarSelect) {
        sidebarSelect.value = imagesPerPage.toString();
    }

    const needsLoading = oldPerPage !== imagesPerPage;

    updateURL();
    updateImageList(filteredImages, needsLoading);
    updateHomepageImageGrid(filteredImages, needsLoading);
}

function selectImage(imageName, image_type) {

    currentImage = { name: imageName, image_type: image_type };

    // Update URL with both image and image_type parameters, preserving search and page
    const urlParams = new URLSearchParams(window.location.search);
    urlParams.set('image', imageName);
    urlParams.set('image_type', image_type);
    const newUrl = `${window.location.pathname}?${urlParams.toString()}`;
    window.history.pushState({}, '', newUrl);

    updateImageHighlights();
    switchImage(imageName, image_type);
}

function updateImageHighlights() {
    if (!currentImage) return;

    const sidebarItems = document.querySelectorAll('.image-item');
    sidebarItems.forEach(item => {
        const imageName = item.dataset.imageName;
        const imageType = item.dataset.imageType;

        if (imageName === currentImage.name && imageType === currentImage.image_type) {
            item.classList.add('selected', 'current-image');
        } else {
            item.classList.remove('selected', 'current-image');
        }
    });

    const homepageItems = document.querySelectorAll('.homepage-image-item');
    homepageItems.forEach(item => {
        const imageName = item.dataset.imageName;
        const imageType = item.dataset.imageType;

        if (imageName === currentImage.name && imageType === currentImage.image_type) {
            item.classList.add('current-image');
        } else {
            item.classList.remove('current-image');
        }
    });
}

function showHomepage() {
    const viewerView = document.getElementById('viewer');
    const viewerIsOpen = viewerView && viewerView.classList.contains('active');
    
    // First click: If viewer is open, close it and keep only search parameter
    if (viewerIsOpen) {
        currentImage = null;
        hideViewer();
        showHomeView();
        
        // Scroll to top when closing viewer
        window.scrollTo({
            top: 0,
            behavior: 'smooth'
        });
        
        // Keep only the search parameter if it exists
        const urlParams = new URLSearchParams(window.location.search);
        const searchParam = urlParams.get('search');
        
        if (searchParam) {
            window.history.pushState({}, '', `${window.location.pathname}?search=${searchParam}`);
        } else {
            window.history.pushState({}, '', window.location.pathname);
        }
        
        return; // Don't clear filters yet!
    }
    
    // Second click: Check if there's a search parameter in URL
    const hasSearchParam = window.location.search.includes('search=');
    
    if (hasSearchParam) {
        // Clear search
        searchQuery = '';
        const searchInput = document.getElementById('viewerSearch');
        if (searchInput) {
            searchInput.value = '';
        }
        
        currentPage = 1;
        
        // Remove the ?search=... from URL
        window.history.pushState({}, '', window.location.pathname);
        
        // Scroll to top
        window.scrollTo({
            top: 0,
            behavior: 'smooth'
        });
        
        // Apply filters and update display
        applySearchFilter();
        updateImageList(filteredImages, true);
        updateHomepageImageGrid(filteredImages, true);
    }
}

function hideViewer() {
    const viewerContainer = document.getElementById('viewerContainer');
    const viewer = document.getElementById('viewer');
    const sampleName = document.getElementById('sampleName');
    const homepage = document.getElementById('homepage');

    if (viewerContainer) {
        viewerContainer.classList.remove('active');
    }
    if (viewer) {
        viewer.classList.remove('active');
    }
    if (sampleName) {
        sampleName.classList.remove('active');
    }
    if (homepage) {
        homepage.classList.add('active');
    }
}

function showHomeView() {
    const viewerContainer = document.getElementById('viewerContainer');
    const viewer = document.getElementById('viewer');
    const sampleName = document.getElementById('sampleName');
    const homepage = document.getElementById('homepage');

    if (viewerContainer) {
        viewerContainer.classList.remove('active');
    }
    if (viewer) {
        viewer.classList.remove('active');
    }
    if (sampleName) {
        sampleName.classList.remove('active');
    }
    if (homepage) {
        homepage.classList.add('active');
    }
}

function showViewer() {
    const homepage = document.getElementById('homepage');
    const viewerContainer = document.getElementById('viewerContainer');
    const viewer = document.getElementById('viewer');
    const sampleName = document.getElementById('sampleName');

    homepage.classList.remove('active');
    viewerContainer.classList.add('active');
    viewer.classList.add('active');
    sampleName.classList.add('active');
    
    setTimeout(() => {
        scrollToViewer();
    }, 50);
}

function scrollToViewer() {
    const header = document.querySelector('.site-header');
    const headerHeight = header ? header.offsetHeight : 0;

    window.scrollTo({
        top: headerHeight,
        behavior: 'smooth'
    });
}

function getResolutionMM(resolution) {

    const [widthPx, heightPx] = resolution.split('x').map(Number);
    const micronsPerPixel = 0.69;
    const widthMM = (widthPx * micronsPerPixel) / 1000;
    const heightMM = (heightPx * micronsPerPixel) / 1000;
    return {
        widthMM: widthMM.toFixed(2),
        heightMM: heightMM.toFixed(2)
    };
}

function initCurrentImage() {

    const urlParams = new URLSearchParams(window.location.search);
    const imageName = urlParams.get('image');
    const imageType = urlParams.get('image_type');

    if (imageName && imageType) {
        currentImage = { name: imageName, image_type: imageType };
        updateImageHighlights();
    }
}

function setAnnotationTool(tool) {
    if (!anno) return;

    currentTool = tool;

    if (tool === 'pan') {
        anno.setDrawingEnabled(false);
        if (viewer) viewer.setMouseNavEnabled(true);
    } else {
        anno.setDrawingEnabled(true);
        anno.setDrawingTool(tool);

        if (viewer) viewer.setMouseNavEnabled(false);
    }

    document.querySelectorAll('.tool-btn').forEach(btn => {
        btn.classList.remove('active');
        if ((tool === 'pan' && btn.dataset.mode === 'pan') || 
            (tool !== 'pan' && btn.dataset.mode === 'draw')) {
            btn.classList.add('active');
        }
    });

    const panBtn = document.getElementById('floatingPanBtn');
    const drawBtn = document.getElementById('floatingDrawBtn');

    if (panBtn && drawBtn) {
        panBtn.classList.toggle('active', tool === 'pan');
        drawBtn.classList.toggle('active', tool !== 'pan');
    }

    console.log(`Switched to tool: ${tool}`);
}

function clearAnnotations() {
    if (anno) {
        const annotations = anno.getAnnotations();
        if (annotations.length > 0) {
            if (confirm(`Are you sure you want to delete all ${annotations.length} annotations?`)) {
                anno.clearAnnotations();
                console.log('All annotations cleared');
                isAnnotated = false;
            }
        } else {
            console.log('No annotations to clear');
        }
    }
}

function getAnnotations() {
    return anno ? anno.getAnnotations() : [];
}
function loadAnnotations(annotations) {
    if (anno && Array.isArray(annotations)) {
        const processedAnnotations = annotations.map(annotation => {

            let style;
            const tagStyle = getTagStyle(annotation); 
            let existingStyle = annotation.style || annotation.opts?.style || annotation.underlying?.style; 

            if (tagStyle) {

                style = {
                    color: tagStyle.color,
                    width: existingStyle?.width || currentWidth
                };
            } else if (existingStyle) {

                style = {
                    color: existingStyle.color || currentColor,
                    width: existingStyle.width || currentWidth
                };
            } else {

                style = {
                    color: currentColor,
                    width: currentWidth
                };
            }

            if (tagStyle && style.color) { 
                 const tag = annotation.body?.find(b => b.purpose === 'tagging')?.value; 
                 if (tag) {
                     const existingTagEntry = tagColorMap.find(([t]) => t === tag);
                     if (!existingTagEntry) {
                         tagColorMap.push([tag, style.color]); 
                         console.log(`Added color mapping for tag "${tag}": ${style.color} and width: ${style.width}px`);
                     }
                 }
            }

            return { ...annotation, style };
        });

        processedAnnotations.forEach(annotation => {
            if (annotation.style) {
                const colorHex = annotation.style.color.replace('#', '');
                const uniqueClass = `annotation-${colorHex}-${annotation.style.width}px`;
                createAnnotationCSS(uniqueClass, annotation.style.color, annotation.style.width);
            }
        });

        anno.setAnnotations(processedAnnotations);
        console.log(`Loaded ${annotations.length} annotations`);
        isAnnotated = processedAnnotations.length > 0;
    }
}

async function saveAnnotations() {
    if (!anno || !currentImage) return;

    const annotations = anno.getAnnotations();
    if (annotations.length === 0) {
        alert('No annotations to save');
        return;
    }

    const annotationsWithStyle = annotations.map(annotation => ({
        ...annotation,
        style: annotation.style || { color: '#000000', width: 4 }
    }));

    try {
        const response = await fetch('/api/annotations/save', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                image_id: currentImage.name,
                image_type: currentImage.image_type,
                annotations: annotationsWithStyle
            })
        });

        const result = await response.json();
        if (result.success) {
            showNotification(result.message || 'Annotations saved successfully', 'success');
        } else {
            showNotification(result.error || 'Error saving annotations', 'error');
        }
    } catch (error) {
        console.error('Error saving annotations:', error);
        showNotification('Error saving annotations to server', 'error');
    }
}

function downloadAnnotations() {
    if (!anno) return;

    const annotations = anno.getAnnotations();
    if (annotations.length === 0) {
        alert('No annotations to download');
        return;
    }

    const annotationsWithStyle = annotations.map(annotation => ({
        ...annotation,
        style: annotation.style || { color: '#000000', width: 4 }
    }));

    const blob = new Blob([JSON.stringify(annotationsWithStyle, null, 2)], {
        type: 'application/json'
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const filename = currentImage ? `${currentImage.name}_annotations.json` : 'annotations.json';
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

async function loadAnnotationsFromServer(imageId, imageType) {
    try {
        const response = await fetch(`/api/annotations/load/${imageId}/${imageType}`);
        const result = await response.json();

        if (result.success && result.annotations && result.annotations.length > 0) {
            loadAnnotations(result.annotations);
            console.log(`Loaded ${result.annotations.length} annotations from server`);
        }
    } catch (error) {
        console.error('Error loading annotations from server:', error);
    }
}

function showNotification(message, type = 'info') {
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.textContent = message;
    notification.style.cssText = `
        position: fixed;
        top: 140px;
        right: 20px;
        padding: 12px 20px;
        border-radius: 8px;
        background: ${type === 'success' ? '#d4edda' : type === 'error' ? '#f8d7da' : '#d1ecf1'};
        color: ${type === 'success' ? '#155724' : type === 'error' ? '#721c24' : '#0c5460'};
        border: 1px solid ${type === 'success' ? '#c3e6cb' : type === 'error' ? '#f5c6cb' : '#bee5eb'};
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
        z-index: 10000;
        animation: slideIn 0.3s ease-out;
    `;
    document.body.appendChild(notification);

    setTimeout(() => {
        notification.style.animation = 'slideOut 0.3s ease-out';
        setTimeout(() => notification.remove(), 300);
    }, 3000);
}

function updateStyle(property, value) {
    if (property === 'color') {
        currentColor = value;
        console.log(`New annotations will use color: ${value}`);
    } else if (property === 'width') {
        currentWidth = value;
        console.log(`New annotations will use width: ${value}px`);
    }

    updateControlsDisplay();

    if (isEditingAnnotation && selectedAnnotation) {
        updateSelectedAnnotationStyle(property, value);
    }
}

function updateAnnotationColor(color) {
    updateStyle('color', color);
}

function updateAnnotationWidth(width) {
    updateStyle('width', width);
}

function updateControlsDisplay() {

    ['colorPicker', 'floatingColorPicker'].forEach(id => {
        const element = document.getElementById(id);
        if (element) element.value = currentColor;
    });

    const colorControl = document.getElementById('floatingColorControl');
    if (colorControl) {
        colorControl.style.setProperty('--current-color', currentColor);
    }

    const thicknessSlider = document.getElementById('thicknessSlider');
    const thicknessValue = document.getElementById('thicknessValue');
    const floatingWidthSlider = document.getElementById('floatingWidthSlider');
    const floatingWidthValue = document.querySelector('.floating-width-value');

    if (thicknessSlider) thicknessSlider.value = currentWidth;
    if (thicknessValue) thicknessValue.textContent = `${currentWidth}`;
    if (floatingWidthSlider) floatingWidthSlider.value = currentWidth;
    if (floatingWidthValue) floatingWidthValue.textContent = `${currentWidth}`;
}

function toggleAnnotations() {
    if (anno) {
        const isVisible = anno.element.style.display !== 'none';
        anno.element.style.display = isVisible ? 'none' : 'block';
        console.log(`Annotations ${isVisible ? 'hidden' : 'visible'}`);
    }
}

function handleAnnotationSelection(annotation) {
    selectedAnnotation = annotation;
    isEditingAnnotation = true;

    if (!annotation.style) {
        const tagStyle = getTagStyle(annotation);
        if (tagStyle) {
            annotation.style = tagStyle;
        } else {
            annotation.style = {
                color: currentColor,
                width: currentWidth
            };
        }
    }

    currentColor = annotation.style.color;
    currentWidth = annotation.style.width;
    updateControlsDisplay();

    const colorHex = currentColor.replace('#', '');
    const uniqueClass = `annotation-${colorHex}-${currentWidth}px`;
    createAnnotationCSS(uniqueClass, currentColor, currentWidth);

    console.log('Selected annotation for editing:', annotation);
}

function handleAnnotationUpload(event) {
    const file = event.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = function(e) {
        try {
            const annotations = JSON.parse(e.target.result);
            loadAnnotations(annotations);
            console.log(`Loaded ${annotations.length} annotations`);
        } catch (error) {
            console.error('Error loading annotations:', error);
            alert('Error loading annotations file. Please make sure it is a valid JSON file.');
        }
    };
    reader.onerror = function(e) {
        console.error('Error reading file:', e);
        alert('Error reading file. Please try again.');
    };
    reader.readAsText(file);

    event.target.value = '';
}

function setFloatingTool(mode) {
    console.log('setFloatingTool called with:', mode);

    if (mode === 'pan') {
        setAnnotationTool('pan');
    } else {

        const drawingMode = document.getElementById('drawingMode')?.value || 'freehand';
        setAnnotationTool(drawingMode);
    }
}

function updateFloatingColor(color) {

    const isFromRecentColors = recentColors.includes(color);
    const previousColor = currentColor;

    updateAnnotationColor(color);

    if (!isFromRecentColors) {

        updateRecentColors(previousColor);
    }

    updateColorGrid();
}

function updateRecentColors(color) {

    if (color !== '#ff0000' && 
        color !== '#00ff00' && 
        color !== currentColor && 
        color !== '#cccccc') {
        recentColors = [color, ...recentColors.filter(c => c !== color)].slice(0, 3);
    }
}

function openInlineColorPicker(plusButton, colorPicker) {
    console.log('Opening inline color picker');

    const isMobile = /iPhone|iPad|iPod|Android/i.test(navigator.userAgent) || 
                    ('ontouchstart' in window) || 
                    (navigator.maxTouchPoints > 0);

    if (isMobile) {

        colorPicker.style.cssText = `
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            width: 50px;
            height: 50px;
            opacity: 1;
            pointer-events: auto;
            border: none;
            padding: 0;
            margin: 0;
            cursor: pointer;
            z-index: 100;
            background: transparent;
        `;
    } else {

        const rect = plusButton.getBoundingClientRect();
        const gridRect = plusButton.closest('.floating-color-grid').getBoundingClientRect();

        colorPicker.style.cssText = `
            position: absolute;
            top: ${rect.top - gridRect.top}px;
            left: ${rect.left - gridRect.left}px;
            width: ${rect.width}px;
            height: ${rect.height}px;
            opacity: 0;
            pointer-events: auto;
            border: none;
            padding: 0;
            margin: 0;
            cursor: pointer;
            z-index: 10;
        `;
    }

    const handleColorChange = (e) => {
        console.log('Inline color picker changed to:', e.target.value);
        updateFloatingColor(e.target.value);

        colorPicker.style.display = 'none';

        const colorControl = document.getElementById('floatingColorControl');
        if (colorControl) {
            colorControl.classList.remove('expanded');
        }

        colorPicker.removeEventListener('change', handleColorChange);
        colorPicker.removeEventListener('input', handleColorChange);
    };

    colorPicker.addEventListener('change', handleColorChange);
    colorPicker.addEventListener('input', handleColorChange);

    if (isMobile) {

        setTimeout(() => {
            colorPicker.focus();
            setTimeout(() => {
                colorPicker.click();
            }, 100);
        }, 50);
    } else {

        requestAnimationFrame(() => {
            colorPicker.focus();
            colorPicker.click();
        });
    }
}
function updateColorGrid() {
    const colorGrid = document.querySelector('.floating-color-grid');
    if (colorGrid) {
        const safeRecentColors = recentColors.filter(color => color && color.startsWith('#'));

        while (safeRecentColors.length < 3) {
            safeRecentColors.push('#cccccc');
        }

        colorGrid.innerHTML = `
            <div class="color-option current-color"
                 data-color="${currentColor}"
                 style="background: ${currentColor};"
                 title="Current Color">
            </div>
            <div class="color-option"
                 data-color="${safeRecentColors[0]}"
                 style="background: ${safeRecentColors[0]};"
                 title="Recent Color">
            </div>
            <div class="color-option"
                 data-color="${safeRecentColors[1]}"
                 style="background: ${safeRecentColors[1]};"
                 title="Recent Color">
            </div>
            <div class="color-option"
                 data-color="${safeRecentColors[2]}"
                 style="background: ${safeRecentColors[2]};"
                 title="Recent Color">
            </div>
            <div class="color-option plus-button"
                 data-action="open-picker"
                 title="Open Color Picker">
                +
            </div>
            <input type="color"
                   class="inline-color-picker"
                   id="inlineColorPicker"
                   value="${currentColor}"
                   style="display: none;">
        `;

        colorGrid.querySelectorAll('.color-option[data-color]').forEach(option => {

            const handleSelect = (e) => {
                e.stopPropagation();
                e.preventDefault();
                const color = option.dataset.color;
                if (color && color.startsWith('#')) {
                    selectGridColor(color);
                }
            };

            option.addEventListener('click', handleSelect);
            option.addEventListener('touchend', handleSelect);
        });

        const plusButton = colorGrid.querySelector('.plus-button[data-action="open-picker"]');
        const inlineColorPicker = colorGrid.querySelector('.inline-color-picker');

        if (plusButton && inlineColorPicker) {
            let isPickerOpen = false;
            let pendingColor = currentColor;

            const handlePlusClick = (e) => {
                e.stopPropagation();
                e.preventDefault();

                if (!isPickerOpen) {

                    isPickerOpen = true;
                    pendingColor = currentColor;

                    plusButton.textContent = '✓';
                    plusButton.title = 'Confirm Color Selection';
                    plusButton.style.backgroundColor = pendingColor;
                    plusButton.style.color = getContrastColor(pendingColor);

                    inlineColorPicker.click();

                } else {

                    console.log('Confirming color selection:', pendingColor);
                    isPickerOpen = false;

                    selectGridColor(pendingColor);

                    resetPlusButton();
                }
            };

            const resetPlusButton = () => {
                plusButton.textContent = '+';
                plusButton.title = 'Open Color Picker';
                plusButton.style.backgroundColor = '';
                plusButton.style.color = '';
                inlineColorPicker.style.display = 'none';
                isPickerOpen = false;
            };

            const handleColorChange = (e) => {
                if (isPickerOpen) {
                    pendingColor = e.target.value;

                    plusButton.style.backgroundColor = pendingColor;
                    plusButton.style.color = getContrastColor(pendingColor);
                }
            };

            const handleColorPickerBlur = (e) => {

                setTimeout(() => {
                    if (isPickerOpen && document.activeElement !== plusButton) {
                        console.log('Color picker cancelled');
                        resetPlusButton();
                    }
                }, 100);
            };

            plusButton.addEventListener('click', handlePlusClick);
            plusButton.addEventListener('touchend', handlePlusClick);

            inlineColorPicker.addEventListener('input', handleColorChange);
            inlineColorPicker.addEventListener('change', handleColorChange);
            inlineColorPicker.addEventListener('blur', handleColorPickerBlur);

            plusButton.addEventListener('contextmenu', (e) => {
                e.preventDefault();
            });
        }
    }
}

function getContrastColor(hexColor) {

    const r = parseInt(hexColor.slice(1, 3), 16);
    const g = parseInt(hexColor.slice(3, 5), 16);
    const b = parseInt(hexColor.slice(5, 7), 16);

    const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;

    return luminance > 0.5 ? '#000000' : '#ffffff';
}

function addColorGridEventListeners() {
    const colorOptions = document.querySelectorAll('.floating-color-grid .color-option');

    colorOptions.forEach(option => {

        option.replaceWith(option.cloneNode(true));
    });

    const freshColorOptions = document.querySelectorAll('.floating-color-grid .color-option');

    freshColorOptions.forEach(option => {
        option.addEventListener('click', function(e) {
            e.preventDefault();
            e.stopPropagation();

            console.log('Color option clicked:', this);

            if (this.classList.contains('plus-button')) {
                console.log('Plus button clicked - opening color picker');
                openColorPickerReliable();
            } else {
                const color = this.getAttribute('data-color');
                if (color && color.startsWith('#')) {
                    console.log('Selecting color:', color);
                    selectGridColor(color);
                }
            }
        });

        option.addEventListener('touchend', function(e) {
            e.preventDefault();
            e.stopPropagation();
            this.click();
        });
    });
}

function selectGridColor(color) {
    if (color && color.startsWith('#')) {
        updateFloatingColor(color);

        const colorControl = document.getElementById('floatingColorControl');
        if (colorControl) {
            colorControl.classList.remove('expanded');
        }
    }
}
function updateSelectedAnnotationStyle(property, value) {
    if (!selectedAnnotation || !anno) return;

    if (!selectedAnnotation.style) {
        selectedAnnotation.style = {};
    }

    selectedAnnotation.style[property] = value;

    console.log(`Updating selected annotation ${property} to:`, value);

    const color = selectedAnnotation.style.color || currentColor;
    const width = selectedAnnotation.style.width || currentWidth;
    const colorHex = color.replace('#', '');
    const uniqueClass = `annotation-${colorHex}-${width}px`;
    createAnnotationCSS(uniqueClass, color, width);

    try {
        const annotationId = selectedAnnotation.id;
        const updatedAnnotation = { ...selectedAnnotation };

        if (window.annotationUpdateTimeout) {
            clearTimeout(window.annotationUpdateTimeout);
        }

        anno.removeAnnotation(selectedAnnotation);

        window.annotationUpdateTimeout = setTimeout(() => {
            try {
                anno.addAnnotation(updatedAnnotation);

                setTimeout(() => {
                    const refreshedAnnotation = anno.getAnnotations().find(a => a.id === annotationId);
                    if (refreshedAnnotation) {
                        selectedAnnotation = refreshedAnnotation;
                        anno.selectAnnotation(refreshedAnnotation);
                    }
                }, 100); 
            } catch (innerError) {
                console.error('Error re-adding annotation:', innerError);
            }
        }, 100); 
    } catch (error) {
        console.error('Error updating annotation style:', error);
    }
}

function updateFloatingWidth(width) {
    updateAnnotationWidth(parseInt(width));
}

function toggleFloatingControl(controlId) {
    const control = document.getElementById(controlId);
    if (control) {
        const isExpanded = control.classList.contains('expanded');

        document.querySelectorAll('.floating-color-control.expanded, .floating-width-control.expanded')
            .forEach(el => el.classList.remove('expanded'));

        if (!isExpanded) {
            control.classList.add('expanded');

            if (controlId === 'floatingColorControl') {
                updateColorGrid();
            }
        }
    }
}
function createFloatingControls() {
    const existingControls = document.querySelector('.floating-controls');
    if (existingControls) {
        existingControls.remove();
    }

    const floatingControlsHTML = `
        <div class="floating-controls">
            <div class="floating-control-group">
                <button class="floating-btn active" id="floatingPanBtn" onclick="setFloatingTool('pan')" title="Pan Mode">
                    <span>⚟</span>
                </button>
                <button class="floating-btn" id="floatingDrawBtn" onclick="setFloatingTool('draw')" title="Draw Mode">
                    <span>✏️</span>
                </button>
                <div class="floating-color-control" id="floatingColorControl" title="Color" style="--current-color: ${currentColor}">
                    <input type="color" class="floating-color-picker" id="floatingColorPicker" value="${currentColor}" style="display: none;">
                    <div class="floating-color-grid">
                    </div>
                </div>
                <div class="floating-width-control" id="floatingWidthControl" title="Width">
                    <span class="floating-width-value">${currentWidth}</span>
                    <input type="range" class="floating-width-slider" id="floatingWidthSlider" min="1" max="10" value="${currentWidth}" oninput="updateFloatingWidth(this.value)">
                </div>
                <div class="floating-tools-divider"></div>
                <button class="floating-btn" onclick="showSaveDialog()" title="Save Options">
                    <span>💾</span>
                </button>
                <button class="floating-btn" onclick="clearAnnotations()" title="Clear All Annotations">
                    <span>🗑️</span>
                </button>
                <button class="floating-btn" onclick="document.getElementById('annotationUpload').click()" title="Load Annotations">
                    <input type="file" id="annotationUpload" accept=".json" style="display: none;" onchange="handleAnnotationUpload(event)"><span>📂</span>
                </button>
            </div>
        </div>
    `;

    const viewer = document.getElementById('viewer');
    if (viewer) {
        viewer.insertAdjacentHTML('beforeend', floatingControlsHTML);
        updateColorGrid(); 
        initFloatingControls();
    }
}
function initFloatingControls() {

    const panBtn = document.getElementById('floatingPanBtn');
    const drawBtn = document.getElementById('floatingDrawBtn');

    if (panBtn) {
        panBtn.addEventListener('click', function(e) {
            e.preventDefault();
            e.stopPropagation();
            setFloatingTool('pan');
        }, { passive: false });

        if (isMobile) {
            panBtn.addEventListener('touchstart', (e) => e.stopPropagation(), { passive: true });
        }
    }

    if (drawBtn) {
        drawBtn.addEventListener('click', function(e) {
            e.preventDefault();
            e.stopPropagation();
            setFloatingTool('draw');
        }, { passive: false });

        if (isMobile) {
            drawBtn.addEventListener('touchstart', (e) => e.stopPropagation(), { passive: true });
        }
    }

    const colorControl = document.getElementById('floatingColorControl');
    if (colorControl) {
        colorControl.addEventListener('click', function(e) {
            if (e.target === colorControl) {
                e.stopPropagation();
                toggleFloatingControl('floatingColorControl');
            }
        }, { passive: false });
    }

    const widthControl = document.getElementById('floatingWidthControl');
    const widthSlider = document.getElementById('floatingWidthSlider');

    if (widthControl) {
        widthControl.addEventListener('click', function(e) {
            if (e.target === widthControl || e.target.classList.contains('floating-width-value')) {
                e.stopPropagation();
                toggleFloatingControl('floatingWidthControl');
            }
        }, { passive: false });
    }

    if (widthSlider) {

        let widthTimeout;
        widthSlider.addEventListener('input', function(e) {
            if (isMobile) {
                clearTimeout(widthTimeout);
                widthTimeout = setTimeout(() => {
                    updateFloatingWidth(e.target.value);
                }, 50);
            } else {
                updateFloatingWidth(e.target.value);
            }
        }, { passive: true });
    }

    document.addEventListener('click', function(e) {
        if (!e.target.closest('.floating-controls')) {
            const expandedControls = document.querySelectorAll('.floating-color-control.expanded, .floating-width-control.expanded');
            expandedControls.forEach(el => el.classList.remove('expanded'));
        }
    }, { passive: true, capture: true });
}

document.addEventListener('DOMContentLoaded', () => {
    initSidebar();
    initImageTypeFilter();
    loadAvailableImages();

    // Check URL parameters for direct image loading
    const urlParams = new URLSearchParams(window.location.search);
    const imageParam = urlParams.get('image');
    const imageType = urlParams.get('image_type') || 'IR';

    if (imageParam) {
        switchImage(imageParam, imageType);
    }

    const colorPicker = document.getElementById('colorPicker');
    const thicknessSlider = document.getElementById('thicknessSlider');

    if (colorPicker) {
        colorPicker.value = currentColor;
        colorPicker.addEventListener('change', (e) => {
            updateAnnotationColor(e.target.value);
        });
    }

    if (thicknessSlider) {
        thicknessSlider.value = currentWidth;
        document.getElementById('thicknessValue').textContent = `${currentWidth}`;
        thicknessSlider.addEventListener('input', (e) => {
            updateAnnotationWidth(parseInt(e.target.value));
        });
    }

    // Add search event listener
    const searchInput = document.getElementById('viewerSearch');
    if (searchInput) {
        searchInput.addEventListener('input', handleSearchInput);
    }

    createFloatingControls();
    let keydownTimeout;
    document.addEventListener('keydown', (e) => {
        if (!anno || e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
    });
});

window.switchImage = switchImage;
window.setAnnotationTool

function getCurrentZoomLevel() {
    return viewer ? viewer.viewport.getZoom() : null;
}

function getZoomRedrawInfo() {
    return {
        threshold: zoomRedrawThreshold,
        enabled: zoomRedrawEnabled,
        currentZoom: getCurrentZoomLevel(),
        lastZoom: lastZoomLevel
    };
}

function redrawAllAnnotations() {
    if (!anno || !isAnnotated || isGestureActive) return;

    const annotations = anno.getAnnotations();
    if (annotations.length === 0) return;

    const maxAnnotations = isMobile ? 10 : 50;
    if (annotations.length > maxAnnotations) {
        console.log(`Skipping redraw - too many annotations (${annotations.length})`);
        return;
    }

    if (window.redrawInProgress) return;
    window.redrawInProgress = true;

    try {
        const currentSelection = selectedAnnotation;
        const wasEditing = isEditingAnnotation;

        isEditingAnnotation = false;

        const originalFormatter = anno.formatters[0];
        anno.formatters = [getZoomRedrawFormatter()];

        const processedAnnotations = annotations.map(annotation => {
            const clone = { ...annotation }; 

            if (!clone.style) {
                const tagStyle = getTagStyle(clone);
                clone.style = tagStyle || { color: currentColor, width: currentWidth };
            }

            return clone;
        });

        anno.clearAnnotations();

        requestAnimationFrame(() => {
            try {

                processedAnnotations.forEach(annotation => {
                    anno.addAnnotation(annotation);
                });

                anno.formatters = [originalFormatter];

                if (currentSelection && wasEditing) {
                    const refreshedAnnotation = anno.getAnnotations().find(a => a.id === currentSelection.id);
                    if (refreshedAnnotation) {
                        selectedAnnotation = refreshedAnnotation;
                        isEditingAnnotation = true;
                        anno.selectAnnotation(refreshedAnnotation);
                    }
                }
            } finally {
                window.redrawInProgress = false;
            }
        });

    } catch (error) {
        console.error('Error in redrawAllAnnotations:', error);
        window.redrawInProgress = false;
    }
}

function handleZoomChange(event) {
    if (!zoomRedrawEnabled || !anno || isGestureActive || !isAnnotated) return;

    const currentZoom = event.zoom;
    const zoomRatio = Math.abs(currentZoom - lastZoomLevel) / lastZoomLevel;

    const threshold = isMobile ? 1.5 : 0.5; 

    if (zoomRatio >= threshold) {

        const callback = () => {
            if (anno && anno.getAnnotations().length > 0 && !isGestureActive) {
                redrawAllAnnotations();
                lastZoomLevel = currentZoom;
            }
        };

        if ('requestIdleCallback' in window) {
            requestIdleCallback(callback, { timeout: 100 });
        } else {
            setTimeout(callback, 50);
        }
    }
}

function processZoomChange(event) {
    const currentZoom = event.zoom;
    const zoomRatio = Math.abs(currentZoom - lastZoomLevel) / lastZoomLevel;

    if (zoomRatio >= zoomRedrawThreshold && !isGestureActive) {
       if (anno && anno.getAnnotations().length > 0 && !isGestureActive) {
            redrawAllAnnotations();
            lastZoomLevel = currentZoom;
        }
    }
}

function createScaleBar() {
    let scaleBarContainer = document.getElementById('scaleBarContainer');

    if (!scaleBarContainer) {
        scaleBarContainer = document.createElement('div');
        scaleBarContainer.id = 'scaleBarContainer';
        document.getElementById('viewer').appendChild(scaleBarContainer);

        const scaleBar = document.createElement('div');
        scaleBar.className = 'scale-bar';
        const scaleLabel = document.createElement('div');
        scaleLabel.className = 'scale-label';

        scaleBarContainer.appendChild(scaleBar);
        scaleBarContainer.appendChild(scaleLabel);
    }

    updateScaleBar();
}

let scaleBarUpdateFrame;
function updateScaleBar() {
    if (!viewer) return;

    if (scaleBarUpdateFrame) {
        cancelAnimationFrame(scaleBarUpdateFrame);
    }

    scaleBarUpdateFrame = requestAnimationFrame(() => {
        try {
            const containerWidth = viewer.viewport.getContainerSize().x;
            const zoom = viewer.viewport.getZoom(true);

            const targetWidth = containerWidth * 0.2;
            const scaleLength = calculateNiceScale(targetWidth / zoom * pixelsPerMicron);
            const pixelWidth = scaleLength / pixelsPerMicron * zoom;

            const scaleBar = document.querySelector('.scale-bar');
            const scaleLabel = document.querySelector('.scale-label');

            if (scaleBar && scaleLabel) {

                scaleBar.style.width = `${pixelWidth}px`;
                scaleLabel.textContent = formatScaleLabel(scaleLength);
            }
        } catch (error) {
            console.warn('Scale bar update error:', error);
        }
        scaleBarUpdateFrame = null;
    });
}

function calculateNiceScale(rough) {

    const scales = [
        0.1, 0.2, 0.5,                     
        1, 2, 5, 10, 20, 50,               
        100, 200, 500,                     
        1000, 2000, 5000, 10000            
    ];

    let scale = scales[0];
    for (const value of scales) {
        if (value <= rough) {
            scale = value;
        } else {
            break;
        }
    }

    return scale;
}

function formatScaleLabel(microns) {
    if (microns >= 1000) {
        const mm = microns / 1000;
        return `${mm} mm`;
    } else if (microns < 1) {
        const nm = microns * 1000;
        return `${nm} nm`;
    } else {
        return `${microns} µm`;
    }
}

function loadImageMetadata(imageName) {
    fetch('/api/available-images')
        .then(response => response.json())
        .then(data => {
            const imageData = data.find(img => img.name === imageName);
            if (imageData) {
                console.log(`Found metadata for ${imageName}: ${imageData.resolution}`);
                const [width, height] = imageData.resolution.split('x').map(Number);

                updateImageProperties(width, height);
                updateScaleBar();
            }
        })
        .catch(error => console.error('Error loading image metadata:', error));
}

function updateImageProperties(width, height) {

    const aspectRatio = width / height;
    if (viewer) {
        viewer.viewport.fitBounds(new OpenSeadragon.Rect(0, 0, aspectRatio, 1));
    }
}

function showSaveDialog() {
    const dialog = document.createElement('div');
    dialog.className = 'save-options-dialog';
    dialog.innerHTML = `
        <div class="save-options-content">
            <button onclick="handleSaveOption('save_annotations')">💾 Save Annotations</button>
            <button onclick="handleSaveOption('download_annotations')">📥 Download Annotations</button>
            <button onclick="handleSaveOption('image')">🖼️ Save Image</button>
            <button class="cancel" onclick="closeSaveDialog()">Cancel</button>
        </div>
    `;
    document.body.appendChild(dialog);

    dialog.addEventListener('click', (e) => {
        if (e.target === dialog) {
            closeSaveDialog();
        }
    });
}

function handleSaveOption(option) {
    if (option === 'save_annotations') {
        saveAnnotations();
    } else if (option === 'download_annotations') {
        downloadAnnotations();
    } else if (option === 'image') {
        saveViewerImage();
    }
    closeSaveDialog();
}

function saveViewerImage() {
    const canvas = document.querySelector('.openseadragon-canvas');
    const scaleBar = document.getElementById('scaleBarContainer');
    
    if (!canvas) {
        console.error('OpenSeadragon canvas not found');
        return;
    }
    
    html2canvas(canvas, {
        logging: false,
        useCORS: true,
        allowTaint: true,
        backgroundColor: null,
        scale: 2
    }).then(canvasResult => {
        if (scaleBar) {
            html2canvas(scaleBar, {
                logging: false,
                useCORS: true,
                allowTaint: true,
                backgroundColor: null,
                scale: 2
            }).then(scaleBarResult => {
                // Create a composite canvas
                const compositeCanvas = document.createElement('canvas');
                const ctx = compositeCanvas.getContext('2d');
                
                // Set composite canvas size to match the main canvas
                compositeCanvas.width = canvasResult.width;
                compositeCanvas.height = canvasResult.height;
                
                // Draw the main canvas
                ctx.drawImage(canvasResult, 0, 0);
                
                // Draw the scale bar in the bottom-left corner
                const scaleBarX = 20;
                const scaleBarY = compositeCanvas.height - scaleBarResult.height - 20;
                ctx.drawImage(scaleBarResult, scaleBarX, scaleBarY);
                
                // Download the composite image
                const link = document.createElement('a');
                link.download = `${currentImage?.name || 'image'}_screenshot.png`;
                link.href = compositeCanvas.toDataURL('image/png');
                link.click();
            }).catch(() => {
                // If scale bar fails, just download the canvas
                const link = document.createElement('a');
                link.download = `${currentImage?.name || 'image'}_screenshot.png`;
                link.href = canvasResult.toDataURL('image/png');
                link.click();
            });
        } else {
            // No scale bar, just download the canvas
            const link = document.createElement('a');
            link.download = `${currentImage?.name || 'image'}_screenshot.png`;
            link.href = canvasResult.toDataURL('image/png');
            link.click();
        }
    }).catch(error => {
        console.error('Screenshot failed:', error);
    });
}

function closeSaveDialog() {
    const dialog = document.querySelector('.save-options-dialog');
    if (dialog) {
        dialog.remove();
    }
}