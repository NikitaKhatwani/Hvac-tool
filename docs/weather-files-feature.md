# Weather Files Feature

## Overview

The Weather Files feature enables users to browse, search, upload, and select EPW (EnergyPlus Weather) files for their building energy simulations. This feature integrates with the existing weather service API and provides a comprehensive UI interface.

## Components Added

### 1. API Client Methods (`apps/ui/ui/client.py`)

Added the following methods to `APIClient`:

- `search_weather_files()` - Search weather files with filters (query, climate zone, country)
- `get_weather_file()` - Get detailed metadata for a specific weather file
- `upload_weather_file()` - Upload custom EPW files
- `get_weather_stats()` - Get library statistics (total files, seeded vs custom)
- `list_climate_zones()` - Get available ASHRAE climate zones
- `list_countries()` - Get available countries
- `download_weather_file_url()` - Generate download URL for EPW files

### 2. Weather Files UI Page (`apps/ui/ui/pages/weather_files.py`)

A comprehensive Streamlit page with three main tabs:

#### **Browse & Search Tab**
- Advanced search with filters:
  - Free text search (location, city, WMO station)
  - Country filter dropdown
  - Climate zone filter dropdown
- Results displayed in a sortable table with:
  - Location details
  - Climate zone
  - WMO station code
  - Source (seeded vs uploaded)
  - Coordinates
- Detailed view for selected weather file:
  - Full location metadata
  - Copy weather file ID to session
  - Download EPW file
  - Select for use in simulation

#### **Upload Custom File Tab**
- File uploader for EPW files
- Automatic validation and metadata parsing
- Duplicate detection (by SHA256 hash)
- Display uploaded file information
- Quick action to use uploaded file in simulation

#### **Statistics Tab**
- Key metrics:
  - Total weather files
  - Seeded files count
  - Custom/uploaded files count
- Distribution visualizations:
  - Weather files by climate zone (bar chart)
  - Weather files by country (top 10, bar chart)

### 3. Navigation Integration (`apps/ui/ui/main.py`)

- Added "Weather Files" to the sidebar navigation menu
- Positioned between "Design Space" and "Results" for logical workflow
- Integrated routing to the new weather files page

### 4. Design Space Integration (`apps/ui/ui/pages/design_space.py`)

Enhanced the simulation submission form:

- **Weather File Selection**:
  - Dropdown to select from available weather files
  - Default option for backward compatibility
  - Auto-select previously chosen weather file from session state
  - Link to browse weather files page
  - Graceful fallback if weather service unavailable

- **Simulation Parameters**:
  - Automatically includes `weather_file_id` in params if selected
  - Maintains all existing building parameter controls

## User Workflow

### Browsing and Selecting Weather Files

1. Navigate to **Weather Files** page
2. Use search filters to find desired location:
   - Enter city name, location, or WMO station
   - Filter by country or climate zone
3. Browse results in the table
4. Select a weather file to view details
5. Click "Use in Simulation" to save selection
6. Return to **Design Space** to submit simulation

### Uploading Custom Weather Files

1. Navigate to **Weather Files** page → **Upload Custom File** tab
2. Click "Choose an EPW file" to select local file
3. Click "Upload File" button
4. System validates and parses metadata automatically
5. Uploaded file becomes available for selection
6. Click "Use This File" to select it for simulation

### Running Simulation with Weather File

1. Navigate to **Design Space** page
2. Select weather file from dropdown (or use previously selected)
3. Adjust building parameters as needed
4. Click "Run Simulation"
5. Weather file ID is automatically included in simulation parameters

## API Integration

The UI integrates with the following weather service endpoints:

- `GET /weather/search` - Search and filter weather files
- `GET /weather/{id}` - Get specific weather file metadata
- `POST /weather/upload` - Upload new EPW file
- `GET /weather/stats` - Get library statistics
- `GET /weather/climate-zones` - List available zones
- `GET /weather/countries` - List available countries
- `GET /weather/{id}/download` - Download EPW file

## Session State Management

The feature uses Streamlit session state to maintain user selections:

- `selected_weather_id` - Currently selected weather file ID
- `weather_results` - Cached search results
- Persists across page navigation
- Auto-populates in Design Space when returning from Weather Files page

## Error Handling

Graceful degradation when weather service is unavailable:

- Design Space shows warning but remains functional
- Default weather file option always available
- Clear user messaging about service status
- Try/except blocks prevent UI crashes

## Visual Design

- Consistent with existing UI styling
- Uses Streamlit components for familiar UX
- Emoji icons for visual clarity (🌦️, 📚, 📤, 📊)
- Color-coded metrics and statistics
- Responsive column layouts
- Expandable sections for detailed information

## Future Enhancements

Potential improvements for future iterations:

1. **Weather File Preview**: Show sample data from EPW file
2. **Map View**: Display weather files on interactive map
3. **Comparison Tool**: Compare multiple weather files side-by-side
4. **Bulk Upload**: Support uploading multiple EPW files at once
5. **Weather File Collections**: Save/organize custom sets of weather files
6. **Advanced Filters**: Temperature ranges, precipitation, solar radiation
7. **Weather File Recommendations**: Suggest similar locations
8. **Usage Analytics**: Track which weather files are most popular

## Testing Considerations

To test the feature:

1. Ensure weather service is running (`apps/weather`)
2. Seed weather files database (`make seed` or run seed script)
3. Start UI service (`streamlit run apps/ui/ui/main.py`)
4. Navigate through all tabs to verify functionality
5. Test upload with valid EPW file
6. Test simulation submission with selected weather file

## Dependencies

No new dependencies required - uses existing:
- `streamlit` for UI components
- `pandas` for data manipulation
- `requests` for API communication
- Existing `core` library for shared types

## Configuration

Uses existing configuration from `core.config`:
- `API_HOST` and `API_PORT` for backend connection
- No additional environment variables needed
