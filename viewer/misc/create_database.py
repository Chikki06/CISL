import sqlite3 as sq
import os

# defining directories
# vis_directory = "D:\Sections\VIS"
# he_directory = "D:\Sections\HE_SAME"
# ir_directory = "D:\Sections\IR"

# related rows (between ir, vis, and he-same)
# pix size 0.69 microns
# have related ir, vis, and he columns and fill them in as needed (con - too many columns)
# store sample id of all images...related ones will have same sample id <-- TRY THIS FIRST? (if we search by sample id, we'll see all related)
# How do I get tissue preparation type? no folders such as FFPE or Frozen --> do half half randomly
# How to get Stain type? --> HE or NA
# dimensions = widthxheight = samples x lines

# ----------------------------------------------------------------------------------------

# Create table (look into specfying other parameters such as NULLable, etc.)
# Walk through the HE-same, IR, and VIS directories (hard coding image types so that you can handle the diff directories differently)
# ----> maybe have a diff function for IR (cuz VIS and HE are the same)
# For VIS and HE
    # file name has sample id --> call a function to extract sample id
    # insert sample id, image type, directory, filename
    # if HE --> stain type = He
    # if VIS --> pixelsize = 0.69 microns
# For IR
    # directory has sample id (last directory in path)
    # IF  filetype = .hdr, insert; otherwise CONTINUE
    # extract pixelsize, bands, and dimensions from header file
    # insert sample id, image type, directory, filename, pixelsize, bands, dimensions

def create_table():
    ## RowID int NOT NULL AUTO_INCREMENT
    ## RowID INTEGER PRIMARY KEY AUTOINCREMENT
    ## PRIMARY KEY (RowID)

    ## col.s for other rows
    ## VIS_RowID VARCHAR(225) DEFAULT NA ## should this be integer??? how to record NA if its an integer??
    ## HE_RowID VARCHAR(225) DEFAULT NA 
    ## IR_RowID VARCHAR(225) DEFAULT NA
    create_table_query = """
                         CREATE TABLE tissue_images (
                         Sample_ID VARCHAR(225),
                         Tissue_Type VARCHAR(225) DEFAULT NA,
                         Stain_Type VARCHAR(225) DEFAULT NA,
                         Tissue_Preparation Type VARCHAR(225) DEFAULT NA,
                         Image_Type VARCHAR(225),
                         Directory VARCHAR(225),
                         Filename VARCHAR(225),
                         Bands VARCHAR(225) DEFAULT NA,
                         Dimensions VARCHAR(225) DEFAULT NA,
                         Pixel_Size VARCHAR(225) DEFAULT NA
                         );
                         """
    cursor.execute(create_table_query)

def get_sample_id(filename):
    parts = filename.split("_")
    parts.pop(-1)
    # parts.pop(-1)
    sample_id = '_'.join(parts)
    return sample_id

def get_ir_info(filename):
    f = open(filename, 'r')
    band_names = ""
    pixel_size = ""
    dimensions = ""
    samples = ""
    lines = ""
    for line in f:
        if ("band names" in line):
            line = f.readline()
            while not("}" in line):
                band_names += line
                line=f.readline()
        if ("pixel size" in line):
            line = f.readline()
            while not("}" in line):
                pixel_size += line
                line=f.readline() 
        if ("samples" in line):
            samples = line.split("=")[-1]
        if ("lines" in line):
            lines = line.split("=")[-1]
    dimensions = samples.strip() + "x" + lines.strip()
    f.close()
    return [band_names, pixel_size, dimensions]


def add_directory_to_db(directory, preparation):
    print('in add dir')
    for filename in os.listdir(directory):
        print(filename)
        f_path = os.path.join(directory, filename)
        if "sacred" in filename or "BFVIS" in filename or "obsolete" in filename: 
            print('in continue')
            continue
        ext = os.path.splitext(filename)[-1].lower()
        if (ext == ".txt"): continue
        if "VIS" in filename: add_visible(filename, f_path, preparation)
        else: add_ir(filename, f_path, preparation)

def add_visible(vis_folder, path, preparation):
    print('in add vis')
    sample_id = get_sample_id(vis_folder)
    sample_path = path.replace('\\', '/')
    sample_file = ""
    for file in os.listdir(path):
        ext = os.path.splitext(file)[-1].lower()
        if (ext == ".hdr" or ext == ".bsq"): continue
        else: sample_file = file
    pixel_size = "0.69"
    query = """
            INSERT INTO tissue_images
            (Sample_ID, Image_Type, Directory, Filename, Pixel_Size, Tissue_Preparation)
            VALUES ("{id}", "{img_type}", "{dir}", "{name}", "{pxl_size}", "{prep}")
            """.format(id=sample_id, img_type="VIS", dir=sample_path, name=sample_file, pxl_size=pixel_size, prep=preparation)
    cursor.execute(query)


def add_ir(ir_folder, path, preparation):
    print('in add ir')
    sample_id = ir_folder
    sample_path = path.replace('\\', '/')
    for file in os.listdir(path):
        f_path = os.path.join(path, file)
        ext = os.path.splitext(file)[-1].lower()
        if (ext == ".hdr"):
            # print("valid: " + f_path)
            [band_names, pixel_size, dimensions] = get_ir_info(f_path)
            ## check if VIS and HE with same sample ID exists
            ## rows = cursor.execute("SELECT * FROM tissue_images WHERE Sample_ID={id};)
            ## rows = rows.fetchall()
            ## check len(rows)
            ## get row id --> rows[1][0]
            query = """
                    INSERT INTO tissue_images
                    (Sample_ID, Image_Type, Directory, Filename, Bands, Dimensions, Pixel_Size, Tissue_Preparation)
                    VALUES ("{id}", "{img_type}", "{dir}", "{name}", "{bands}", "{dim}", "{pxl_size}", "{prep}")
                    """.format(id=sample_id, img_type="IR", dir=sample_path, name=file,
                                bands=band_names, dim=dimensions, pxl_size=pixel_size, prep=preparation)
            cursor.execute(query)

# if __name__=="__main__":
    # table should already be created, just updating

    # sq_connection = sq.connect('sq.db')
    # cursor = sq_connection.cursor()
    # cursor.execute("DROP TABLE IF EXISTS tissue_images")
    # create_table()

    # entering data into sql table
    # walk_through_directory(vis_directory, "VIS")
    # walk_through_directory(he_directory, "HE")
    # walk_through_ir_directory(ir_directory)
    # add_directory_to_db("Z:\Mayo\Trip1\FFPE", "FFPE")
    # print(list(cursor.execute("SELECT * FROM tissue_images")))
    # sq_connection.commit()

# connected rows
# add 3 columns (related ir, related vis, related he), default value = NA
# add unique identifier for each row
# during each insert, if another entry with same sample id is present, populate the related rows info
# function to generate sql command
# populate half entries as FF and half as FFPE