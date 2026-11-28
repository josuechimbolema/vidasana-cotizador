"""Carga los países de Latinoamérica (menos Ecuador, que tiene su propio
`seed_ecuador_geo.py` con TODOS los cantones) en `area_geografica.Pais` /
`Provincia` / `Ciudad`.

Cobertura: las divisiones de primer nivel COMPLETAS de cada país (estados,
departamentos, regiones o provincias según el país) y las ciudades principales
de cada división (la capital de la división va primera). No es el catálogo
municipal completo (México solo tiene 2.469 municipios y Brasil 5.570); para
eso haría falta importar un dataset externo tipo GeoNames.

Idempotente igual que el seed de Ecuador: `get_or_create` por nombre en
MAYÚSCULAS (así lo normaliza `Pais.save()` / `Provincia.save()` /
`Ciudad.save()`), se puede correr varias veces sin duplicar. `timezone` usa
valores válidos de `core.constantes.TIMEZONE_CHOICES` (CheckConstraint en BD).

Uso (desde la raíz del repo):
    python scripts/seed_latam_geo.py
    python scripts/seed_latam_geo.py --dry-run
    python scripts/seed_latam_geo.py --pais PE      # solo un país (código ISO)
"""
import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backcotizador.settings')

import django

django.setup()

from django.db import transaction


# codigo, nombre, prefijo, idioma, timezone (validado contra TIMEZONE_CHOICES),
# provincias: {division: [ciudades] } — la primera ciudad es la capital de la división.
PAISES = [
    {
        'codigo': 'PE', 'nombre': 'Perú', 'codigotelefono': '+51',
        'codigoidioma': 'es', 'timezone': 'America/Lima',
        'provincias': {
            'Lima': ['Lima', 'Huacho', 'Huaral', 'San Vicente de Cañete', 'Barranca'],
            'Callao': ['Callao', 'Ventanilla'],
            'Amazonas': ['Chachapoyas', 'Bagua', 'Bagua Grande'],
            'Áncash': ['Huaraz', 'Chimbote', 'Casma', 'Caraz'],
            'Apurímac': ['Abancay', 'Andahuaylas'],
            'Arequipa': ['Arequipa', 'Camaná', 'Mollendo', 'El Pedregal'],
            'Ayacucho': ['Ayacucho', 'Huanta', 'Puquio'],
            'Cajamarca': ['Cajamarca', 'Jaén', 'Chota', 'Cutervo'],
            'Cusco': ['Cusco', 'Sicuani', 'Quillabamba', 'Urubamba', 'Espinar'],
            'Huancavelica': ['Huancavelica', 'Pampas'],
            'Huánuco': ['Huánuco', 'Tingo María'],
            'Ica': ['Ica', 'Chincha Alta', 'Pisco', 'Nazca'],
            'Junín': ['Huancayo', 'Tarma', 'La Oroya', 'Jauja', 'Satipo', 'La Merced'],
            'La Libertad': ['Trujillo', 'Chepén', 'Pacasmayo', 'Huamachuco', 'Virú'],
            'Lambayeque': ['Chiclayo', 'Lambayeque', 'Ferreñafe'],
            'Loreto': ['Iquitos', 'Yurimaguas', 'Nauta', 'Requena'],
            'Madre de Dios': ['Puerto Maldonado'],
            'Moquegua': ['Moquegua', 'Ilo'],
            'Pasco': ['Cerro de Pasco', 'Oxapampa'],
            'Piura': ['Piura', 'Sullana', 'Talara', 'Paita', 'Sechura', 'Catacaos'],
            'Puno': ['Puno', 'Juliaca', 'Ilave', 'Ayaviri'],
            'San Martín': ['Moyobamba', 'Tarapoto', 'Juanjuí', 'Rioja', 'Nueva Cajamarca'],
            'Tacna': ['Tacna'],
            'Tumbes': ['Tumbes', 'Zarumilla'],
            'Ucayali': ['Pucallpa', 'Aguaytía'],
        },
    },
    {
        'codigo': 'CL', 'nombre': 'Chile', 'codigotelefono': '+56',
        'codigoidioma': 'es', 'timezone': 'America/Santiago',
        'provincias': {
            'Arica y Parinacota': ['Arica', 'Putre'],
            'Tarapacá': ['Iquique', 'Alto Hospicio', 'Pozo Almonte'],
            'Antofagasta': ['Antofagasta', 'Calama', 'Tocopilla', 'Mejillones'],
            'Atacama': ['Copiapó', 'Vallenar', 'Chañaral', 'Caldera'],
            'Coquimbo': ['La Serena', 'Coquimbo', 'Ovalle', 'Illapel', 'Vicuña'],
            'Valparaíso': ['Valparaíso', 'Viña del Mar', 'Quilpué', 'Villa Alemana',
                           'San Antonio', 'Quillota', 'San Felipe', 'Los Andes'],
            'Metropolitana de Santiago': ['Santiago', 'Puente Alto', 'Maipú', 'La Florida',
                                          'Las Condes', 'San Bernardo', 'Providencia',
                                          'Ñuñoa', 'Melipilla', 'Colina'],
            "O'Higgins": ['Rancagua', 'San Fernando', 'Rengo', 'Santa Cruz', 'Machalí'],
            'Maule': ['Talca', 'Curicó', 'Linares', 'Constitución', 'Cauquenes'],
            'Ñuble': ['Chillán', 'San Carlos', 'Bulnes'],
            'Biobío': ['Concepción', 'Talcahuano', 'Los Ángeles', 'Coronel',
                       'San Pedro de la Paz', 'Chiguayante', 'Hualpén', 'Lota'],
            'La Araucanía': ['Temuco', 'Padre Las Casas', 'Villarrica', 'Pucón', 'Angol', 'Victoria'],
            'Los Ríos': ['Valdivia', 'La Unión', 'Panguipulli', 'Río Bueno'],
            'Los Lagos': ['Puerto Montt', 'Osorno', 'Castro', 'Puerto Varas', 'Ancud', 'Frutillar'],
            'Aysén': ['Coyhaique', 'Puerto Aysén', 'Chile Chico'],
            'Magallanes': ['Punta Arenas', 'Puerto Natales', 'Porvenir'],
        },
    },
    {
        'codigo': 'MX', 'nombre': 'México', 'codigotelefono': '+52',
        'codigoidioma': 'es', 'timezone': 'America/Mexico_City',
        'provincias': {
            'Aguascalientes': ['Aguascalientes', 'Jesús María', 'Calvillo'],
            'Baja California': ['Mexicali', 'Tijuana', 'Ensenada', 'Tecate', 'Playas de Rosarito'],
            'Baja California Sur': ['La Paz', 'San José del Cabo', 'Cabo San Lucas',
                                    'Ciudad Constitución', 'Loreto'],
            'Campeche': ['San Francisco de Campeche', 'Ciudad del Carmen', 'Champotón', 'Escárcega'],
            'Chiapas': ['Tuxtla Gutiérrez', 'San Cristóbal de las Casas', 'Tapachula',
                        'Comitán', 'Palenque'],
            'Chihuahua': ['Chihuahua', 'Ciudad Juárez', 'Delicias', 'Cuauhtémoc',
                          'Hidalgo del Parral'],
            'Ciudad de México': ['Ciudad de México'],
            'Coahuila': ['Saltillo', 'Torreón', 'Monclova', 'Piedras Negras', 'Ciudad Acuña'],
            'Colima': ['Colima', 'Manzanillo', 'Tecomán', 'Villa de Álvarez'],
            'Durango': ['Durango', 'Gómez Palacio', 'Lerdo', 'Santiago Papasquiaro'],
            'Estado de México': ['Toluca', 'Ecatepec de Morelos', 'Naucalpan',
                                 'Nezahualcóyotl', 'Tlalnepantla', 'Chimalhuacán',
                                 'Cuautitlán Izcalli', 'Texcoco'],
            'Guanajuato': ['Guanajuato', 'León', 'Irapuato', 'Celaya', 'Salamanca',
                           'San Miguel de Allende'],
            'Guerrero': ['Chilpancingo', 'Acapulco', 'Iguala', 'Taxco', 'Zihuatanejo'],
            'Hidalgo': ['Pachuca', 'Tulancingo', 'Tula de Allende', 'Tizayuca'],
            'Jalisco': ['Guadalajara', 'Zapopan', 'San Pedro Tlaquepaque', 'Tonalá',
                        'Puerto Vallarta', 'Tepatitlán', 'Lagos de Moreno'],
            'Michoacán': ['Morelia', 'Uruapan', 'Zamora', 'Lázaro Cárdenas',
                          'Apatzingán', 'Pátzcuaro'],
            'Morelos': ['Cuernavaca', 'Jiutepec', 'Cuautla', 'Temixco'],
            'Nayarit': ['Tepic', 'Bahía de Banderas', 'Santiago Ixcuintla', 'Compostela'],
            'Nuevo León': ['Monterrey', 'Guadalupe', 'San Nicolás de los Garza', 'Apodaca',
                           'San Pedro Garza García', 'Santa Catarina', 'General Escobedo'],
            'Oaxaca': ['Oaxaca de Juárez', 'Salina Cruz', 'Juchitán', 'San Juan Bautista Tuxtepec',
                       'Huajuapan de León', 'Puerto Escondido'],
            'Puebla': ['Puebla', 'Tehuacán', 'San Martín Texmelucan', 'Atlixco',
                       'San Pedro Cholula'],
            'Querétaro': ['Querétaro', 'San Juan del Río', 'Corregidora', 'El Marqués'],
            'Quintana Roo': ['Chetumal', 'Cancún', 'Playa del Carmen', 'Cozumel', 'Tulum'],
            'San Luis Potosí': ['San Luis Potosí', 'Soledad de Graciano Sánchez',
                                'Ciudad Valles', 'Matehuala', 'Rioverde'],
            'Sinaloa': ['Culiacán', 'Mazatlán', 'Los Mochis', 'Guasave', 'Guamúchil'],
            'Sonora': ['Hermosillo', 'Ciudad Obregón', 'Nogales', 'San Luis Río Colorado',
                       'Navojoa', 'Guaymas'],
            'Tabasco': ['Villahermosa', 'Cárdenas', 'Comalcalco', 'Macuspana'],
            'Tamaulipas': ['Ciudad Victoria', 'Reynosa', 'Matamoros', 'Nuevo Laredo',
                           'Tampico', 'Ciudad Madero', 'Altamira'],
            'Tlaxcala': ['Tlaxcala', 'Apizaco', 'Huamantla', 'San Pablo del Monte'],
            'Veracruz': ['Xalapa', 'Veracruz', 'Coatzacoalcos', 'Córdoba', 'Orizaba',
                         'Poza Rica', 'Minatitlán', 'Boca del Río'],
            'Yucatán': ['Mérida', 'Valladolid', 'Tizimín', 'Progreso', 'Kanasín'],
            'Zacatecas': ['Zacatecas', 'Fresnillo', 'Guadalupe', 'Jerez'],
        },
    },
    {
        'codigo': 'CO', 'nombre': 'Colombia', 'codigotelefono': '+57',
        'codigoidioma': 'es', 'timezone': 'America/Bogota',
        'provincias': {
            'Bogotá D.C.': ['Bogotá'],
            'Amazonas': ['Leticia'],
            'Antioquia': ['Medellín', 'Bello', 'Itagüí', 'Envigado', 'Apartadó', 'Rionegro', 'Turbo'],
            'Arauca': ['Arauca', 'Saravena'],
            'Atlántico': ['Barranquilla', 'Soledad', 'Malambo', 'Sabanalarga'],
            'Bolívar': ['Cartagena', 'Magangué', 'Turbaco'],
            'Boyacá': ['Tunja', 'Duitama', 'Sogamoso', 'Chiquinquirá'],
            'Caldas': ['Manizales', 'La Dorada', 'Chinchiná'],
            'Caquetá': ['Florencia', 'San Vicente del Caguán'],
            'Casanare': ['Yopal', 'Aguazul', 'Villanueva'],
            'Cauca': ['Popayán', 'Santander de Quilichao'],
            'Cesar': ['Valledupar', 'Aguachica'],
            'Chocó': ['Quibdó', 'Istmina'],
            'Córdoba': ['Montería', 'Lorica', 'Sahagún', 'Cereté'],
            'Cundinamarca': ['Soacha', 'Facatativá', 'Zipaquirá', 'Chía', 'Fusagasugá',
                             'Girardot', 'Mosquera', 'Madrid'],
            'Guainía': ['Inírida'],
            'Guaviare': ['San José del Guaviare'],
            'Huila': ['Neiva', 'Pitalito', 'Garzón'],
            'La Guajira': ['Riohacha', 'Maicao', 'Uribia'],
            'Magdalena': ['Santa Marta', 'Ciénaga', 'Fundación'],
            'Meta': ['Villavicencio', 'Acacías', 'Granada'],
            'Nariño': ['Pasto', 'Tumaco', 'Ipiales'],
            'Norte de Santander': ['Cúcuta', 'Ocaña', 'Pamplona', 'Villa del Rosario'],
            'Putumayo': ['Mocoa', 'Puerto Asís'],
            'Quindío': ['Armenia', 'Calarcá', 'Montenegro'],
            'Risaralda': ['Pereira', 'Dosquebradas', 'Santa Rosa de Cabal'],
            'San Andrés y Providencia': ['San Andrés', 'Providencia'],
            'Santander': ['Bucaramanga', 'Floridablanca', 'Girón', 'Piedecuesta',
                          'Barrancabermeja', 'San Gil'],
            'Sucre': ['Sincelejo', 'Corozal'],
            'Tolima': ['Ibagué', 'Espinal', 'Melgar', 'Honda'],
            'Valle del Cauca': ['Cali', 'Palmira', 'Buenaventura', 'Tuluá', 'Cartago',
                                'Buga', 'Jamundí', 'Yumbo'],
            'Vaupés': ['Mitú'],
            'Vichada': ['Puerto Carreño'],
        },
    },
    {
        'codigo': 'AR', 'nombre': 'Argentina', 'codigotelefono': '+54',
        'codigoidioma': 'es', 'timezone': 'America/Argentina/Buenos_Aires',
        'provincias': {
            'Ciudad Autónoma de Buenos Aires': ['Buenos Aires'],
            'Buenos Aires': ['La Plata', 'Mar del Plata', 'Bahía Blanca', 'Tandil',
                             'San Nicolás de los Arroyos', 'Quilmes', 'Lanús',
                             'Lomas de Zamora', 'Morón', 'San Isidro', 'Tigre', 'Pilar',
                             'Junín', 'Pergamino', 'Olavarría', 'Necochea', 'Avellaneda',
                             'San Justo', 'Merlo', 'Moreno', 'Zárate', 'Campana',
                             'Luján', 'Mercedes', 'Chivilcoy', 'Azul'],
            'Catamarca': ['San Fernando del Valle de Catamarca', 'Tinogasta', 'Andalgalá'],
            'Chaco': ['Resistencia', 'Presidencia Roque Sáenz Peña', 'Villa Ángela', 'Charata'],
            'Chubut': ['Rawson', 'Comodoro Rivadavia', 'Trelew', 'Puerto Madryn', 'Esquel'],
            'Córdoba': ['Córdoba', 'Río Cuarto', 'Villa María', 'Villa Carlos Paz',
                        'San Francisco', 'Alta Gracia', 'Bell Ville', 'Río Tercero'],
            'Corrientes': ['Corrientes', 'Goya', 'Paso de los Libres', 'Curuzú Cuatiá', 'Mercedes'],
            'Entre Ríos': ['Paraná', 'Concordia', 'Gualeguaychú', 'Concepción del Uruguay',
                           'Gualeguay', 'Victoria'],
            'Formosa': ['Formosa', 'Clorinda'],
            'Jujuy': ['San Salvador de Jujuy', 'Palpalá', 'Perico', 'San Pedro de Jujuy',
                      'Libertador General San Martín', 'Humahuaca', 'Tilcara'],
            'La Pampa': ['Santa Rosa', 'General Pico'],
            'La Rioja': ['La Rioja', 'Chilecito'],
            'Mendoza': ['Mendoza', 'San Rafael', 'Godoy Cruz', 'Guaymallén', 'Las Heras',
                        'Maipú', 'Luján de Cuyo', 'San Martín', 'Malargüe', 'Tunuyán'],
            'Misiones': ['Posadas', 'Oberá', 'Eldorado', 'Puerto Iguazú', 'Apóstoles'],
            'Neuquén': ['Neuquén', 'San Martín de los Andes', 'Cutral Có', 'Plottier',
                        'Zapala', 'Villa La Angostura'],
            'Río Negro': ['Viedma', 'San Carlos de Bariloche', 'General Roca', 'Cipolletti',
                          'Villa Regina', 'El Bolsón'],
            'Salta': ['Salta', 'San Ramón de la Nueva Orán', 'Tartagal', 'Cafayate', 'Metán'],
            'San Juan': ['San Juan', 'Caucete', 'San José de Jáchal'],
            'San Luis': ['San Luis', 'Villa Mercedes', 'Merlo'],
            'Santa Cruz': ['Río Gallegos', 'Caleta Olivia', 'El Calafate', 'Pico Truncado'],
            'Santa Fe': ['Santa Fe', 'Rosario', 'Rafaela', 'Venado Tuerto', 'Reconquista',
                         'Santo Tomé', 'Villa Gobernador Gálvez', 'Esperanza'],
            'Santiago del Estero': ['Santiago del Estero', 'La Banda', 'Termas de Río Hondo'],
            'Tierra del Fuego': ['Ushuaia', 'Río Grande', 'Tolhuin'],
            'Tucumán': ['San Miguel de Tucumán', 'Yerba Buena', 'Tafí Viejo', 'Concepción',
                        'Banda del Río Salí', 'Monteros'],
        },
    },
    {
        'codigo': 'VE', 'nombre': 'Venezuela', 'codigotelefono': '+58',
        'codigoidioma': 'es', 'timezone': 'America/Caracas',
        'provincias': {
            'Distrito Capital': ['Caracas'],
            'Amazonas': ['Puerto Ayacucho'],
            'Anzoátegui': ['Barcelona', 'Puerto La Cruz', 'El Tigre', 'Lechería', 'Anaco'],
            'Apure': ['San Fernando de Apure', 'Guasdualito'],
            'Aragua': ['Maracay', 'Turmero', 'La Victoria', 'Cagua', 'El Limón'],
            'Barinas': ['Barinas', 'Socopó'],
            'Bolívar': ['Ciudad Bolívar', 'Ciudad Guayana', 'Upata'],
            'Carabobo': ['Valencia', 'Puerto Cabello', 'Guacara', 'Los Guayos', 'Naguanagua'],
            'Cojedes': ['San Carlos', 'Tinaquillo'],
            'Delta Amacuro': ['Tucupita'],
            'Falcón': ['Coro', 'Punto Fijo', 'Puerto Cumarebo'],
            'Guárico': ['San Juan de los Morros', 'Calabozo', 'Valle de la Pascua', 'Zaraza'],
            'La Guaira': ['La Guaira', 'Catia La Mar', 'Maiquetía'],
            'Lara': ['Barquisimeto', 'Cabudare', 'Carora', 'El Tocuyo'],
            'Mérida': ['Mérida', 'El Vigía', 'Tovar', 'Ejido'],
            'Miranda': ['Los Teques', 'Guarenas', 'Guatire', 'Petare', 'Charallave',
                        'Ocumare del Tuy', 'Santa Teresa del Tuy'],
            'Monagas': ['Maturín', 'Punta de Mata', 'Caripito'],
            'Nueva Esparta': ['La Asunción', 'Porlamar', 'Pampatar', 'Juan Griego'],
            'Portuguesa': ['Guanare', 'Acarigua', 'Araure'],
            'Sucre': ['Cumaná', 'Carúpano', 'Güiria'],
            'Táchira': ['San Cristóbal', 'Táriba', 'Rubio', 'San Antonio del Táchira', 'La Fría'],
            'Trujillo': ['Trujillo', 'Valera', 'Boconó'],
            'Yaracuy': ['San Felipe', 'Yaritagua', 'Chivacoa'],
            'Zulia': ['Maracaibo', 'Cabimas', 'Ciudad Ojeda', 'San Francisco', 'Machiques',
                      'Santa Bárbara del Zulia'],
        },
    },
    {
        'codigo': 'BO', 'nombre': 'Bolivia', 'codigotelefono': '+591',
        'codigoidioma': 'es', 'timezone': 'America/La_Paz',
        'provincias': {
            'La Paz': ['La Paz', 'El Alto', 'Viacha', 'Copacabana'],
            'Santa Cruz': ['Santa Cruz de la Sierra', 'Montero', 'Warnes', 'La Guardia', 'Camiri'],
            'Cochabamba': ['Cochabamba', 'Quillacollo', 'Sacaba', 'Villa Tunari'],
            'Chuquisaca': ['Sucre', 'Monteagudo', 'Camargo'],
            'Oruro': ['Oruro', 'Challapata', 'Huanuni'],
            'Potosí': ['Potosí', 'Uyuni', 'Tupiza', 'Villazón', 'Llallagua'],
            'Tarija': ['Tarija', 'Yacuiba', 'Bermejo', 'Villamontes'],
            'Beni': ['Trinidad', 'Riberalta', 'Guayaramerín'],
            'Pando': ['Cobija'],
        },
    },
    {
        'codigo': 'UY', 'nombre': 'Uruguay', 'codigotelefono': '+598',
        'codigoidioma': 'es', 'timezone': 'America/Montevideo',
        'provincias': {
            'Montevideo': ['Montevideo'],
            'Canelones': ['Canelones', 'Ciudad de la Costa', 'Las Piedras', 'Pando',
                          'Santa Lucía', 'Atlántida'],
            'Maldonado': ['Maldonado', 'Punta del Este', 'San Carlos', 'Piriápolis'],
            'Artigas': ['Artigas', 'Bella Unión'],
            'Cerro Largo': ['Melo', 'Río Branco'],
            'Colonia': ['Colonia del Sacramento', 'Carmelo', 'Juan Lacaze', 'Nueva Helvecia'],
            'Durazno': ['Durazno', 'Sarandí del Yi'],
            'Flores': ['Trinidad'],
            'Florida': ['Florida', 'Sarandí Grande'],
            'Lavalleja': ['Minas', 'José Pedro Varela'],
            'Paysandú': ['Paysandú', 'Guichón'],
            'Río Negro': ['Fray Bentos', 'Young'],
            'Rivera': ['Rivera', 'Tranqueras'],
            'Rocha': ['Rocha', 'Chuy', 'La Paloma', 'Castillos'],
            'Salto': ['Salto'],
            'San José': ['San José de Mayo', 'Libertad', 'Ciudad del Plata'],
            'Soriano': ['Mercedes', 'Dolores', 'Cardona'],
            'Tacuarembó': ['Tacuarembó', 'Paso de los Toros'],
            'Treinta y Tres': ['Treinta y Tres', 'Vergara'],
        },
    },
    {
        'codigo': 'PY', 'nombre': 'Paraguay', 'codigotelefono': '+595',
        'codigoidioma': 'es', 'timezone': 'America/Asuncion',
        'provincias': {
            'Asunción': ['Asunción'],
            'Central': ['Areguá', 'San Lorenzo', 'Luque', 'Lambaré', 'Fernando de la Mora',
                        'Capiatá', 'Ñemby', 'Itauguá', 'Mariano Roque Alonso', 'Villa Elisa',
                        'Limpio'],
            'Alto Paraná': ['Ciudad del Este', 'Presidente Franco', 'Hernandarias', 'Minga Guazú'],
            'Itapúa': ['Encarnación', 'Hohenau', 'Obligado'],
            'Caaguazú': ['Coronel Oviedo', 'Caaguazú'],
            'Guairá': ['Villarrica'],
            'Concepción': ['Concepción', 'Horqueta'],
            'Amambay': ['Pedro Juan Caballero', 'Bella Vista'],
            'San Pedro': ['San Pedro de Ycuamandiyú', 'San Estanislao'],
            'Cordillera': ['Caacupé', 'Tobatí', 'Piribebuy'],
            'Paraguarí': ['Paraguarí', 'Carapeguá', 'Yaguarón'],
            'Misiones': ['San Juan Bautista', 'Ayolas', 'Santa Rosa'],
            'Ñeembucú': ['Pilar'],
            'Caazapá': ['Caazapá', 'San Juan Nepomuceno'],
            'Canindeyú': ['Salto del Guairá', 'Curuguaty'],
            'Presidente Hayes': ['Villa Hayes', 'Benjamín Aceval'],
            'Boquerón': ['Filadelfia', 'Loma Plata', 'Mariscal Estigarribia'],
            'Alto Paraguay': ['Fuerte Olimpo'],
        },
    },
    {
        'codigo': 'BR', 'nombre': 'Brasil', 'codigotelefono': '+55',
        'codigoidioma': 'pt', 'timezone': 'America/Sao_Paulo',
        'provincias': {
            'São Paulo': ['São Paulo', 'Campinas', 'Guarulhos', 'Santos',
                          'São Bernardo do Campo', 'Santo André', 'Osasco', 'Ribeirão Preto',
                          'Sorocaba', 'São José dos Campos', 'Bauru', 'Piracicaba'],
            'Rio de Janeiro': ['Rio de Janeiro', 'Niterói', 'Duque de Caxias', 'Nova Iguaçu',
                               'São Gonçalo', 'Petrópolis', 'Campos dos Goytacazes',
                               'Volta Redonda'],
            'Minas Gerais': ['Belo Horizonte', 'Uberlândia', 'Contagem', 'Juiz de Fora',
                             'Betim', 'Montes Claros', 'Uberaba', 'Ouro Preto'],
            'Espírito Santo': ['Vitória', 'Vila Velha', 'Serra', 'Cariacica',
                               'Cachoeiro de Itapemirim'],
            'Bahia': ['Salvador', 'Feira de Santana', 'Vitória da Conquista', 'Camaçari',
                      'Ilhéus', 'Juazeiro', 'Porto Seguro'],
            'Sergipe': ['Aracaju', 'Nossa Senhora do Socorro', 'Itabaiana'],
            'Alagoas': ['Maceió', 'Arapiraca'],
            'Pernambuco': ['Recife', 'Jaboatão dos Guararapes', 'Olinda', 'Caruaru',
                           'Petrolina', 'Paulista'],
            'Paraíba': ['João Pessoa', 'Campina Grande', 'Patos'],
            'Rio Grande do Norte': ['Natal', 'Mossoró', 'Parnamirim'],
            'Ceará': ['Fortaleza', 'Caucaia', 'Juazeiro do Norte', 'Sobral', 'Maracanaú'],
            'Piauí': ['Teresina', 'Parnaíba', 'Picos'],
            'Maranhão': ['São Luís', 'Imperatriz', 'Caxias', 'Timon'],
            'Pará': ['Belém', 'Ananindeua', 'Santarém', 'Marabá', 'Castanhal', 'Altamira'],
            'Amapá': ['Macapá', 'Santana'],
            'Amazonas': ['Manaus', 'Parintins', 'Itacoatiara', 'Manacapuru'],
            'Roraima': ['Boa Vista'],
            'Rondônia': ['Porto Velho', 'Ji-Paraná', 'Ariquemes', 'Vilhena'],
            'Acre': ['Rio Branco', 'Cruzeiro do Sul'],
            'Tocantins': ['Palmas', 'Araguaína', 'Gurupi'],
            'Goiás': ['Goiânia', 'Aparecida de Goiânia', 'Anápolis', 'Rio Verde', 'Luziânia'],
            'Distrito Federal': ['Brasília'],
            'Mato Grosso': ['Cuiabá', 'Várzea Grande', 'Rondonópolis', 'Sinop'],
            'Mato Grosso do Sul': ['Campo Grande', 'Dourados', 'Três Lagoas', 'Corumbá'],
            'Paraná': ['Curitiba', 'Londrina', 'Maringá', 'Ponta Grossa', 'Cascavel',
                       'Foz do Iguaçu', 'São José dos Pinhais'],
            'Santa Catarina': ['Florianópolis', 'Joinville', 'Blumenau', 'Chapecó', 'Itajaí',
                               'Criciúma', 'Lages', 'Balneário Camboriú'],
            'Rio Grande do Sul': ['Porto Alegre', 'Caxias do Sul', 'Pelotas', 'Canoas',
                                  'Santa Maria', 'Gravataí', 'Novo Hamburgo', 'São Leopoldo',
                                  'Rio Grande', 'Passo Fundo', 'Uruguaiana'],
        },
    },
    {
        'codigo': 'GT', 'nombre': 'Guatemala', 'codigotelefono': '+502',
        'codigoidioma': 'es', 'timezone': 'America/Guatemala',
        'provincias': {
            'Guatemala': ['Ciudad de Guatemala', 'Mixco', 'Villa Nueva', 'Amatitlán',
                          'Villa Canales'],
            'Alta Verapaz': ['Cobán', 'San Pedro Carchá', 'Chisec'],
            'Baja Verapaz': ['Salamá', 'Rabinal'],
            'Chimaltenango': ['Chimaltenango', 'Tecpán'],
            'Chiquimula': ['Chiquimula', 'Esquipulas'],
            'El Progreso': ['Guastatoya', 'Sanarate'],
            'Escuintla': ['Escuintla', 'Santa Lucía Cotzumalguapa', 'Puerto San José'],
            'Huehuetenango': ['Huehuetenango', 'Chiantla'],
            'Izabal': ['Puerto Barrios', 'Morales', 'Livingston'],
            'Jalapa': ['Jalapa'],
            'Jutiapa': ['Jutiapa', 'Asunción Mita'],
            'Petén': ['Flores', 'San Benito', 'Poptún'],
            'Quetzaltenango': ['Quetzaltenango', 'Coatepeque', 'Salcajá'],
            'Quiché': ['Santa Cruz del Quiché', 'Chichicastenango', 'Nebaj'],
            'Retalhuleu': ['Retalhuleu', 'Champerico'],
            'Sacatepéquez': ['Antigua Guatemala', 'Ciudad Vieja', 'Sumpango'],
            'San Marcos': ['San Marcos', 'Malacatán', 'San Pedro Sacatepéquez'],
            'Santa Rosa': ['Cuilapa', 'Barberena', 'Chiquimulilla'],
            'Sololá': ['Sololá', 'Panajachel', 'Santiago Atitlán'],
            'Suchitepéquez': ['Mazatenango', 'Chicacao'],
            'Totonicapán': ['Totonicapán', 'Momostenango'],
            'Zacapa': ['Zacapa', 'Gualán'],
        },
    },
    {
        'codigo': 'HN', 'nombre': 'Honduras', 'codigotelefono': '+504',
        'codigoidioma': 'es', 'timezone': 'America/Tegucigalpa',
        'provincias': {
            'Francisco Morazán': ['Tegucigalpa', 'Valle de Ángeles', 'Talanga'],
            'Cortés': ['San Pedro Sula', 'Puerto Cortés', 'Choloma', 'Villanueva', 'La Lima'],
            'Atlántida': ['La Ceiba', 'Tela'],
            'Choluteca': ['Choluteca', 'San Marcos de Colón'],
            'Colón': ['Trujillo', 'Tocoa'],
            'Comayagua': ['Comayagua', 'Siguatepeque'],
            'Copán': ['Santa Rosa de Copán', 'Copán Ruinas', 'La Entrada'],
            'El Paraíso': ['Yuscarán', 'Danlí', 'El Paraíso'],
            'Gracias a Dios': ['Puerto Lempira'],
            'Intibucá': ['La Esperanza', 'Intibucá'],
            'Islas de la Bahía': ['Roatán', 'Utila', 'Guanaja'],
            'La Paz': ['La Paz', 'Marcala'],
            'Lempira': ['Gracias'],
            'Ocotepeque': ['Nueva Ocotepeque'],
            'Olancho': ['Juticalpa', 'Catacamas'],
            'Santa Bárbara': ['Santa Bárbara', 'Quimistán'],
            'Valle': ['Nacaome', 'San Lorenzo', 'Amapala'],
            'Yoro': ['Yoro', 'El Progreso', 'Olanchito'],
        },
    },
    {
        'codigo': 'SV', 'nombre': 'El Salvador', 'codigotelefono': '+503',
        'codigoidioma': 'es', 'timezone': 'America/El_Salvador',
        'provincias': {
            'San Salvador': ['San Salvador', 'Soyapango', 'Mejicanos', 'Apopa', 'Ilopango',
                             'San Marcos'],
            'La Libertad': ['Santa Tecla', 'Antiguo Cuscatlán', 'La Libertad', 'Colón'],
            'Santa Ana': ['Santa Ana', 'Metapán', 'Chalchuapa'],
            'San Miguel': ['San Miguel', 'Chinameca'],
            'Ahuachapán': ['Ahuachapán', 'Atiquizaya'],
            'Cabañas': ['Sensuntepeque', 'Ilobasco'],
            'Chalatenango': ['Chalatenango', 'Nueva Concepción', 'La Palma'],
            'Cuscatlán': ['Cojutepeque', 'Suchitoto'],
            'La Paz': ['Zacatecoluca', 'Olocuilta'],
            'La Unión': ['La Unión', 'Santa Rosa de Lima'],
            'Morazán': ['San Francisco Gotera', 'Perquín'],
            'San Vicente': ['San Vicente', 'Tecoluca'],
            'Sonsonate': ['Sonsonate', 'Izalco', 'Acajutla', 'Juayúa'],
            'Usulután': ['Usulután', 'Jiquilisco', 'Santiago de María'],
        },
    },
    {
        'codigo': 'NI', 'nombre': 'Nicaragua', 'codigotelefono': '+505',
        'codigoidioma': 'es', 'timezone': 'America/Managua',
        'provincias': {
            'Managua': ['Managua', 'Ciudad Sandino', 'Tipitapa', 'Ticuantepe'],
            'Boaco': ['Boaco', 'Camoapa'],
            'Carazo': ['Jinotepe', 'Diriamba'],
            'Chinandega': ['Chinandega', 'El Viejo', 'Corinto'],
            'Chontales': ['Juigalpa', 'Santo Tomás'],
            'Estelí': ['Estelí', 'Condega'],
            'Granada': ['Granada', 'Nandaime'],
            'Jinotega': ['Jinotega', 'San Rafael del Norte'],
            'León': ['León', 'Nagarote', 'La Paz Centro'],
            'Madriz': ['Somoto'],
            'Masaya': ['Masaya', 'Nindirí', 'Niquinohomo'],
            'Matagalpa': ['Matagalpa', 'Sébaco', 'Ciudad Darío'],
            'Nueva Segovia': ['Ocotal', 'Jalapa'],
            'Río San Juan': ['San Carlos'],
            'Rivas': ['Rivas', 'San Juan del Sur', 'Tola'],
            'Costa Caribe Norte': ['Bilwi', 'Siuna'],
            'Costa Caribe Sur': ['Bluefields', 'Nueva Guinea', 'Corn Island'],
        },
    },
    {
        'codigo': 'CR', 'nombre': 'Costa Rica', 'codigotelefono': '+506',
        'codigoidioma': 'es', 'timezone': 'America/Costa_Rica',
        'provincias': {
            'San José': ['San José', 'Desamparados', 'San Isidro de El General', 'Escazú',
                         'Santa Ana', 'Curridabat'],
            'Alajuela': ['Alajuela', 'Ciudad Quesada', 'Grecia', 'San Ramón', 'Atenas'],
            'Cartago': ['Cartago', 'Paraíso', 'Turrialba', 'Tres Ríos'],
            'Heredia': ['Heredia', 'Barva', 'Santo Domingo', 'Puerto Viejo de Sarapiquí'],
            'Guanacaste': ['Liberia', 'Nicoya', 'Santa Cruz', 'Cañas', 'Tilarán'],
            'Puntarenas': ['Puntarenas', 'Quepos', 'Golfito', 'Esparza', 'Jacó'],
            'Limón': ['Limón', 'Guápiles', 'Siquirres', 'Puerto Viejo de Talamanca'],
        },
    },
    {
        'codigo': 'PA', 'nombre': 'Panamá', 'codigotelefono': '+507',
        'codigoidioma': 'es', 'timezone': 'America/Panama',
        'provincias': {
            'Panamá': ['Ciudad de Panamá', 'San Miguelito', 'Chepo'],
            'Panamá Oeste': ['La Chorrera', 'Arraiján', 'Capira'],
            'Colón': ['Colón', 'Portobelo'],
            'Coclé': ['Penonomé', 'Aguadulce', 'Antón'],
            'Chiriquí': ['David', 'Boquete', 'Puerto Armuelles', 'Volcán'],
            'Bocas del Toro': ['Bocas del Toro', 'Changuinola', 'Almirante'],
            'Darién': ['La Palma', 'Yaviza'],
            'Herrera': ['Chitré', 'Ocú'],
            'Los Santos': ['Las Tablas', 'Pedasí', 'Los Santos'],
            'Veraguas': ['Santiago de Veraguas', 'Soná', 'Atalaya'],
        },
    },
    {
        'codigo': 'CU', 'nombre': 'Cuba', 'codigotelefono': '+53',
        'codigoidioma': 'es', 'timezone': 'America/Havana',
        'provincias': {
            'La Habana': ['La Habana'],
            'Pinar del Río': ['Pinar del Río', 'Viñales', 'Consolación del Sur'],
            'Artemisa': ['Artemisa', 'San Antonio de los Baños', 'Guanajay'],
            'Mayabeque': ['San José de las Lajas', 'Güines'],
            'Matanzas': ['Matanzas', 'Cárdenas', 'Varadero', 'Colón'],
            'Cienfuegos': ['Cienfuegos', 'Cruces'],
            'Villa Clara': ['Santa Clara', 'Sagua la Grande', 'Remedios', 'Caibarién'],
            'Sancti Spíritus': ['Sancti Spíritus', 'Trinidad'],
            'Ciego de Ávila': ['Ciego de Ávila', 'Morón'],
            'Camagüey': ['Camagüey', 'Florida', 'Nuevitas'],
            'Las Tunas': ['Las Tunas', 'Puerto Padre'],
            'Granma': ['Bayamo', 'Manzanillo'],
            'Holguín': ['Holguín', 'Banes', 'Moa', 'Gibara'],
            'Santiago de Cuba': ['Santiago de Cuba', 'Palma Soriano'],
            'Guantánamo': ['Guantánamo', 'Baracoa'],
            'Isla de la Juventud': ['Nueva Gerona'],
        },
    },
    {
        'codigo': 'DO', 'nombre': 'República Dominicana', 'codigotelefono': '+1809',
        'codigoidioma': 'es', 'timezone': 'America/Santo_Domingo',
        'provincias': {
            'Distrito Nacional': ['Santo Domingo'],
            'Santo Domingo': ['Santo Domingo Este', 'Santo Domingo Norte',
                              'Santo Domingo Oeste', 'Boca Chica'],
            'Santiago': ['Santiago de los Caballeros', 'Tamboril'],
            'La Altagracia': ['Higüey', 'Punta Cana', 'Bávaro'],
            'La Romana': ['La Romana'],
            'San Pedro de Macorís': ['San Pedro de Macorís'],
            'Puerto Plata': ['Puerto Plata', 'Sosúa', 'Cabarete'],
            'La Vega': ['La Vega', 'Constanza', 'Jarabacoa'],
            'Espaillat': ['Moca'],
            'Duarte': ['San Francisco de Macorís'],
            'Barahona': ['Barahona'],
            'Azua': ['Azua'],
            'San Cristóbal': ['San Cristóbal', 'Bajos de Haina'],
            'Peravia': ['Baní'],
            'San Juan': ['San Juan de la Maguana'],
            'Monseñor Nouel': ['Bonao'],
            'Monte Plata': ['Monte Plata'],
            'Hato Mayor': ['Hato Mayor'],
            'El Seibo': ['Santa Cruz de El Seibo'],
            'María Trinidad Sánchez': ['Nagua'],
            'Samaná': ['Samaná', 'Las Terrenas'],
            'Hermanas Mirabal': ['Salcedo'],
            'Sánchez Ramírez': ['Cotuí'],
            'Monte Cristi': ['Monte Cristi'],
            'Valverde': ['Mao'],
            'Santiago Rodríguez': ['Sabaneta'],
            'Dajabón': ['Dajabón'],
            'Elías Piña': ['Comendador'],
            'Baoruco': ['Neiba'],
            'Independencia': ['Jimaní'],
            'Pedernales': ['Pedernales'],
            'San José de Ocoa': ['San José de Ocoa'],
        },
    },
    {
        'codigo': 'HT', 'nombre': 'Haití', 'codigotelefono': '+509',
        'codigoidioma': 'fr', 'timezone': 'America/Port-au-Prince',
        'provincias': {
            'Ouest': ['Puerto Príncipe', 'Carrefour', 'Delmas', 'Pétion-Ville',
                      'Croix-des-Bouquets'],
            'Nord': ['Cabo Haitiano', 'Limbé'],
            'Nord-Est': ['Fort-Liberté', 'Ouanaminthe'],
            'Nord-Ouest': ['Port-de-Paix'],
            'Artibonite': ['Gonaïves', 'Saint-Marc'],
            'Centre': ['Hinche', 'Mirebalais'],
            'Sud': ['Les Cayes', 'Aquin'],
            'Sud-Est': ['Jacmel'],
            "Grand'Anse": ['Jérémie'],
            'Nippes': ['Miragoâne'],
        },
    },
    {
        'codigo': 'PR', 'nombre': 'Puerto Rico', 'codigotelefono': '+1787',
        'codigoidioma': 'es', 'timezone': 'America/Puerto_Rico',
        'provincias': {
            # PR no tiene divisiones de primer nivel: una sola "provincia" con los
            # municipios principales.
            'Puerto Rico': ['San Juan', 'Bayamón', 'Carolina', 'Ponce', 'Caguas',
                            'Guaynabo', 'Arecibo', 'Mayagüez', 'Trujillo Alto',
                            'Fajardo', 'Humacao', 'Aguadilla'],
        },
    },
]


def run(dry_run=False, solo_pais=None, log=print):
    from area_geografica.models import Pais, Provincia, Ciudad

    paises = [p for p in PAISES if not solo_pais or p['codigo'] == solo_pais.upper()]
    if not paises:
        log(f'No conozco el país "{solo_pais}". Códigos: '
            + ', '.join(p['codigo'] for p in PAISES))
        return

    total_prov = sum(len(p['provincias']) for p in paises)
    total_ciud = sum(len(c) for p in paises for c in p['provincias'].values())
    log(f'Sembrando {len(paises)} países: {total_prov} divisiones y {total_ciud} ciudades...')

    if dry_run:
        log('DRY RUN -- no se escribe nada.')
        for p in paises:
            ciudades = sum(len(c) for c in p['provincias'].values())
            log(f'  {p["nombre"]}: {len(p["provincias"])} divisiones, {ciudades} ciudades')
        return

    for datos in paises:
        prov_nuevas = ciud_nuevas = 0
        with transaction.atomic():
            pais, _ = Pais.objects.get_or_create(
                nombre=datos['nombre'].upper(),
                defaults={
                    'codigo': datos['codigo'],
                    'codigotelefono': datos['codigotelefono'],
                    'codigoidioma': datos['codigoidioma'],
                    'timezone': datos['timezone'],
                },
            )
            for prov_nombre, ciudades in datos['provincias'].items():
                provincia, creada = Provincia.objects.get_or_create(
                    nombre=prov_nombre.upper(), pais=pais,
                )
                if creada:
                    prov_nuevas += 1
                for ciudad in ciudades:
                    _, ciud_creada = Ciudad.objects.get_or_create(
                        nombre=ciudad.upper(), provincia=provincia,
                    )
                    if ciud_creada:
                        ciud_nuevas += 1
        log(f'  {datos["nombre"]}: {prov_nuevas} divisiones y {ciud_nuevas} ciudades nuevas.')

    log('Listo.')


def main():
    parser = argparse.ArgumentParser(
        description='Carga Latinoamérica (divisiones + ciudades principales) salvo Ecuador.')
    parser.add_argument('--dry-run', action='store_true', help='No escribe cambios, solo reporta.')
    parser.add_argument('--pais', help='Código ISO de un solo país (ej. PE, MX, BR).')
    args = parser.parse_args()
    run(dry_run=args.dry_run, solo_pais=args.pais)


if __name__ == '__main__':
    main()
