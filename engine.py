import ee
# import geemap
import datetime
ee.Authenticate()
ee.Initialize(project= 'refined-center-489114-i3')


def get_image(lon, lat, months_back = 6, max_cloud = 20):

  aoi = ee.Geometry.Point([lon, lat]).buffer(1000)
  end = ee.Date(datetime.datetime.now().isoformat())         
  start = end.advance(-months_back, 'month')
  col = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
          .filterBounds(aoi)
          .filterDate(start, end)
          .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', max_cloud))
          .sort('CLOUDY_PIXEL_PERCENTAGE'))
  
  count = col.size().getInfo()
  if count == 0 :
    return None
  return col.first()

def water_ndci(img):
  ndci = img.normalizedDifference(['B5', 'B4'])
  ndwi  = img.normalizedDifference(['B3', 'B8'])
  water = ndwi.gt(0.15).And(img.select('B8').lt(1500))
  return ndci.updateMask(water)

def check_water(lat, lon, radius_m=800):
  img  = get_image(lon, lat)
  if img is None:
       return None, "No clean satellite image found"
  zone = ee.Geometry.Point([lon, lat]).buffer(radius_m)
  ndci = water_ndci(img).clip(zone)
  stats = ndci.reduceRegion(ee.Reducer.mean(), zone, scale=10, maxPixels=1e9)
  score = stats.get('nd').getInfo()

  if score is None:                       verdict = "No water detected"
  elif score > 0.2:                       verdict = "DIRTY — high algae/chlorophyll"
  elif score > 0.05:                      verdict = "MODERATE"
  else:                                   verdict = "CLEAN-ish"

  return score, verdict

# def show_water(lat, lon, radius_m=800):
#   img  = get_image(lon, lat)
#   zone = ee.Geometry.Point([lon, lat]).buffer(radius_m)
#   ndci = water_ndci(img).clip(zone)
#   Map = geemap.Map()
#   Map.centerObject(zone, 15)
#   Map.addLayer(img, {'bands':['B4','B3','B2'],'min':0,'max':2500}, 'True Color')
#   Map.addLayer(ndci, {'min':-0.1,'max':0.4,
#                 'palette':['blue','cyan','green','yellow','orange','red']}, 'Dirtiness')
#   return Map

if __name__ == "__main__": 
    score, verdict = check_water(12.93417, 77.66278, radius_m=1500)   
    if score is None:
        print(f"Bellandur → {verdict}")
    else:
        print(f"Bellandur → {score:.3f}  {verdict}")



